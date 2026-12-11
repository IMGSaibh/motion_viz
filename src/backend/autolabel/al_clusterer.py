#!/usr/bin/env python
# -*- coding: utf-8 -*-

from __future__ import annotations

import os
import json
import pickle
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Tuple, Union, Optional

import numpy as np
from sklearn.decomposition import PCA
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score

os.environ["TF_CPP_MIN_LOG_LEVEL"] = "3"

from tensorflow.keras.models import Model
from tensorflow.keras.layers import Input, Dense, LeakyReLU
import tensorflow as tf
from tensorflow.keras.callbacks import EarlyStopping, ReduceLROnPlateau

from dataclasses import dataclass, field
from scipy.spatial.transform import Rotation as R


# ------------------------------------------------------------------- #
# Dimension‑reducer
# ------------------------------------------------------------------- #
class BaseReducer(ABC):
    """Abstract reducer - subclasses must implement ``fit_transform``."""

    @abstractmethod
    def fit(self, X: np.ndarray) -> np.ndarray:
        ...

    @abstractmethod  
    def transform(self, X: np.ndarray, model: Any) ->  Any:
        ...    

    @abstractmethod
    def save(self, reducer_obj: Any, out_dir: Path, stem: str) -> Path:
        """Persist the fitted reducer and return the saved file path."""
        ...

# ------------------------------------------------------------------- #
# PCA implementation
# ------------------------------------------------------------------- #
@dataclass
class PCAReducer(BaseReducer):
    n_components: int = 6
    random_state: int = 42

    def fit(self, X: np.ndarray) -> PCA:
        pca = PCA(n_components=self.n_components, random_state=self.random_state)
        pca.fit(X)       
        return pca

    def transform(self, X: np.ndarray, model: PCA) -> np.ndarray:        
        X_red = pca.transform(X)
        return X_red

    def save(self, reducer_obj: PCA, out_dir: Path, stem: str) -> Path:
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{stem}_pca.pkl"
        with path.open("wb") as file:
            pickle.dump(reducer_obj, file)
        return path


@dataclass
class QuaternionPCAReducer(BaseReducer):
    n_components: int = 6
    random_state: int = 42

    @staticmethod
    def _quat_inverse(q: np.ndarray) -> np.ndarray:
        """
        Quaternion inverse for unit quaternions.

        Parameters
        ----------
        q : (..., 4)
            Quaternion in (x,y,z,w) format.
        """
        q_inv = q.copy()
        q_inv[..., :3] *= -1.0
        return q_inv

    @staticmethod
    def _quat_multiply(q1: np.ndarray, q2: np.ndarray) -> np.ndarray:
        """
        Quaternion multiplication.

        Parameters
        ----------
        q1, q2 : (...,4)
            Quaternions in (x,y,z,w) format.
        """
        x1, y1, z1, w1 = np.moveaxis(q1, -1, 0)
        x2, y2, z2, w2 = np.moveaxis(q2, -1, 0)

        return np.stack(
            [
                w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
                w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
                w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
                w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
            ],
            axis=-1,
        )

    @staticmethod
    def _quat_log(q: np.ndarray) -> np.ndarray:
        """
        Logarithmic map from S³ to tangent space.

        Parameters
        ----------
        q : (...,4)
            Unit quaternion (x,y,z,w)

        Returns
        -------
        (...,3)
            Tangent-space coordinates.
        """
        q = q / np.linalg.norm(q, axis=-1, keepdims=True)

        xyz = q[..., :3]
        w = np.clip(q[..., 3], -1.0, 1.0)

        sin_half_theta = np.linalg.norm(xyz, axis=-1)
        theta = 2.0 * np.arctan2(sin_half_theta, w)

        out = np.zeros_like(xyz)

        mask = sin_half_theta > 1e-8

        out[mask] = (
            xyz[mask]
            / sin_half_theta[mask, None]
            * theta[mask, None]
        )

        return out

    def _compute_reference_quaternions(
        self,
        X: np.ndarray,
    ) -> np.ndarray:
        """
        Compute one reference quaternion per joint.
        """
        n_joints = X.shape[1] // 4

        quats = X.reshape(-1, n_joints, 4)

        refs = []

        for joint_idx in range(n_joints):
            q = quats[:, joint_idx]

            ref = q[0]

            dots = np.sum(q * ref, axis=-1)

            q = q * np.where(dots[:, None] < 0.0, -1.0, 1.0)

            mean_q = np.mean(q, axis=0)
            mean_q /= np.linalg.norm(mean_q)

            refs.append(mean_q)

        return np.stack(refs)

    def _to_tangent_space(
        self,
        X: np.ndarray,
        ref_quats: np.ndarray,
    ) -> np.ndarray:
        """
        Convert flattened quaternion features
        to flattened tangent-space vectors.
        """
        n_samples = X.shape[0]
        n_joints = X.shape[1] // 4

        quats = X.reshape(n_samples, n_joints, 4)

        dots = np.sum(
            quats * ref_quats[None],
            axis=-1,
            keepdims=True,
        )

        signs = np.where(dots < 0.0, -1.0, 1.0)

        quats = quats * signs

        q_rel = self._quat_multiply(
            self._quat_inverse(ref_quats[None]),
            quats,
        )

        tangent = self._quat_log(q_rel)

        return tangent.reshape(n_samples, n_joints * 3)

    def fit(self, X: np.ndarray) -> dict:
        ref_quats = self._compute_reference_quaternions(X)

        X_tangent = self._to_tangent_space(
            X,
            ref_quats,
        )

        pca = PCA(
            n_components=self.n_components,
            random_state=self.random_state,
        )

        pca.fit(X_tangent)

        return {
            "pca": pca,
            "ref_quats": ref_quats,
        }

    def transform(
        self,
        X: np.ndarray,
        model: dict,
    ) -> np.ndarray:
        X_tangent = self._to_tangent_space(
            X,
            model["ref_quats"],
        )

        return model["pca"].transform(X_tangent)

    def save(
        self,
        reducer_obj: dict,
        out_dir: Path,
        stem: str,
    ) -> Path:
        out_dir.mkdir(parents=True, exist_ok=True)

        path = out_dir / f"{stem}_quat_pca.pkl"

        with path.open("wb") as file:
            pickle.dump(reducer_obj, file)

        return path
# ------------------------------------------------------------------- #
# Auto‑Encoder implementation (TensorFlow / Keras)
# ------------------------------------------------------------------- #
@dataclass
class AutoEncoderReducer(BaseReducer):
    encoding_dim: int = 8
    hidden_layers: Tuple[int, ...] = (256,)
    epochs: int = 500
    batch_size: int = 128
    verbose: int = 0
    random_state: int = 42

    import tensorflow as tf

    def quaternion_loss(self, y_true, y_pred):

        y_true = tf.reshape(
            y_true, (-1, tf.shape(y_true)[1] // 4, 4)
        )

        y_pred = tf.reshape(
            y_pred, (-1, tf.shape(y_pred)[1] // 4, 4)
        )

        y_true = tf.math.l2_normalize(
            y_true, axis=-1, epsilon=1e-7
        )

        y_pred = tf.math.l2_normalize(
            y_pred, axis=-1, epsilon=1e-7
        )

        dot = tf.reduce_sum(y_true * y_pred, axis=-1)

        loss = 1.0 - tf.square(dot)

        return tf.reduce_mean(loss)

    def _build_ae(self, input_dim: int) -> Model:      
        
        inp = Input(shape=(input_dim,))
        x = inp
        if not hasattr(self.hidden_layers, '__iter__'):
            self.hidden_layers = [self.hidden_layers]
        for units in self.hidden_layers:
            x = Dense(units)(x)
            x = LeakyReLU(negative_slope=0.1)(x)

        bottleneck = Dense(self.encoding_dim, name="bottleneck")(x)

        # decoder (mirrored)
        x = bottleneck
        for units in reversed(self.hidden_layers):
            x = Dense(units)(x)
            x = LeakyReLU(negative_slope=0.1)(x)

        out = Dense(input_dim)(x)

        # custom normalization layer to produce normalized quaternions
        #out = tf.keras.layers.Lambda(
        #    lambda t: tf.math.l2_normalize(
        #        tf.reshape(t, (-1, input_dim // 4, 4)),
        #        axis=-1,
        #        epsilon=1e-7
        #    ),
        #    output_shape=(input_dim // 4, 4),
        #)(out)

        out = tf.keras.layers.Flatten()(out)

        ae = Model(inp, out)
        ae.compile(optimizer="adam", loss=self.quaternion_loss)
        return ae

    # -----------------------------------------------------------------
    def fit(self, X: np.ndarray) -> Model:

        callbacks = [
            EarlyStopping(
                monitor="val_loss",
                patience=15,
                restore_best_weights=True
            ),
            ReduceLROnPlateau(
                monitor="val_loss",
                factor=0.5,
                patience=5,
                min_lr=1e-6,
                verbose=0
            ),
        ]

        ae = self._build_ae(X.shape[1])

        ae.fit(
            X,
            X,
            epochs=self.epochs,
            batch_size=self.batch_size,
            validation_split=0.2,
            shuffle=True,
            verbose=self.verbose,
            callbacks=callbacks,
        )

        return ae
       

    def transform(self, X: np.ndarray, autoencoder: Model) -> np.ndarray:

        encoder = Model(autoencoder.input, autoencoder.get_layer("bottleneck").output)

        X_reduced = encoder.predict(
            X,
            batch_size=self.batch_size,
            verbose=self.verbose
        ) 
            
        return X_reduced

    # -----------------------------------------------------------------
    def save(self, reducer_obj: Model, out_dir: Path, stem: str) -> Path:
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{stem}_ae.keras"
        reducer_obj.save(path)

        from tensorflow.keras.models import Model, load_model

        #autoencoder = load_autoencoder_for_inference(reducer_path)
        autoencoder = load_model(path, safe_mode=False, compile=False)

        return path

    def evaluate_quaternion_reconstruction(self, y_true, y_pred):

        # Reshape: (poses, joints, 4)
        q_true = y_true.reshape(y_true.shape[0], -1, 4)
        q_pred = y_pred.reshape(y_pred.shape[0], -1, 4)

        # Normalize quaternions
        q_true = q_true / np.maximum(
            np.linalg.norm(q_true, axis=-1, keepdims=True), 1e-8
        )
        q_pred = q_pred / np.maximum(
            np.linalg.norm(q_pred, axis=-1, keepdims=True), 1e-8
        )

        # Quaternion dot product
        dot = np.sum(q_true * q_pred, axis=-1)

        # Account for q and -q equivalence
        dot = np.abs(dot)
        dot = np.clip(dot, 0.0, 1.0)

        # Geodesic angular distance in degrees
        angles = np.degrees(2.0 * np.arccos(dot))

        # Overall statistics across all poses and joints
        metrics = {
            "mean_error": np.mean(angles),
            "median_error": np.median(angles),
            "p95_error": np.percentile(angles, 95),
            "max_error": np.max(angles),
            "std_error": np.std(angles),
        }

        # Statistics per joint
        metrics["joint_mean"] = np.mean(angles, axis=0)
        metrics["joint_median"] = np.median(angles, axis=0)
        metrics["joint_p95"] = np.percentile(angles, 95, axis=0)

        return metrics



# ------------------------------------------------------------------- #
# Clusterer
# ------------------------------------------------------------------- #
class BaseClusterer(ABC):
    """Abstract clustering algorithm."""

    @abstractmethod
    def fit(self, X: np.ndarray) -> None:
        """Fit the clustering model on ``X``."""
        ...

    @abstractmethod
    def predict(self, X: np.ndarray) -> np.ndarray:
        """Return cluster labels for each row of ``X``."""
        ...

    @abstractmethod
    def silhouette(self, X: np.ndarray, labels: np.ndarray) -> float:
        """Return the silhouette score for the given clustering."""
        ...

    @abstractmethod
    def save(self, out_dir: Path, stem: str) -> Path:
        """Persist the fitted model and return the file path."""
        ...


# ------------------------------------------------------------------- #
# K‑means implementation
# ------------------------------------------------------------------- #
@dataclass
class KMeansClusterer(BaseClusterer):
    n_clusters: int = 20
    random_state: int = 42
    n_init: int = 10

    # internal attribute – filled after ``fit`` is called
    _model: KMeans | None = field(init=False, default=None)

    def fit(self, X: np.ndarray) -> None:
        self._model = KMeans(
            n_clusters=self.n_clusters,
            random_state=self.random_state,
            n_init=self.n_init,
        )
        self._model.fit(X)

    def predict(self, X: np.ndarray) -> np.ndarray:
        if self._model is None:
            raise RuntimeError("Call .fit() before .predict().")
        return self._model.predict(X)

    def silhouette(self, X: np.ndarray, labels: np.ndarray) -> float:
        return silhouette_score(X, labels)

    def save(self, out_dir: Path, stem: str) -> Path:
        if self._model is None:
            raise RuntimeError("Fit the model before saving.")
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{stem}_kmeans.pkl"
        with path.open("wb") as file:
            pickle.dump(self._model, file)
        return path

# ------------------------------------------------------------------- #
# QuaternionKMedoidsClusterer
# ------------------------------------------------------------------- #

@dataclass
class QuaternionKMedoidsClusterer(BaseClusterer):
    """
    K-Medoids clustering using quaternion geodesic distance.

    Input:
        X.shape = (n_samples, n_joints * 4)

    Quaternion convention:
        [x, y, z, w]
    """

    n_clusters: int = 20
    random_state: int = 42
    max_iter: int = 300

    joint_weights: Optional[np.ndarray] = None

    _medoid_indices: Optional[np.ndarray] = field(
        init=False, default=None
    )

    _medoids: Optional[np.ndarray] = field(
        init=False, default=None
    )

    _X_train: Optional[np.ndarray] = field(
        init=False, default=None, repr=False
    )

    # ---------------------------------------------------------
    # Validation
    # ---------------------------------------------------------

    def _validate_X(self, X):
        X = np.asarray(X, dtype=float)

        if X.ndim != 2 or X.shape[1] % 4 != 0:
            raise ValueError(
                "X must have shape (n_samples, n_joints * 4)."
            )

        if not np.all(np.isfinite(X)):
            raise ValueError("X contains NaN or infinite values.")

        if np.any(np.linalg.norm(
            X.reshape(-1, 4), axis=1
        ) < 1e-12):
            raise ValueError("Zero-length quaternion detected.")

        return X

    # ---------------------------------------------------------
    # Pairwise quaternion distances
    # ---------------------------------------------------------

    def _distance_matrix(self, X, Y=None):

        X = X.reshape(len(X), -1, 4)

        if Y is None:
            Y = X
        else:
            Y = Y.reshape(len(Y), -1, 4)

        X = X / np.linalg.norm(X, axis=-1, keepdims=True)
        Y = Y / np.linalg.norm(Y, axis=-1, keepdims=True)

        dots = np.einsum("ijk,ljk->ilj", X, Y)

        dots = np.clip(np.abs(dots), 0.0, 1.0)

        angles = 2.0 * np.arccos(dots)

        if self.joint_weights is not None:

            weights = np.asarray(
                self.joint_weights, dtype=float
            )

            if len(weights) != X.shape[1]:
                raise ValueError(
                    "One weight is required per joint."
                )

            if np.any(weights < 0) or weights.sum() <= 0:
                raise ValueError(
                    "Joint weights must be non-negative and nonzero."
                )

            distances_squared = np.sum(
                angles**2 * weights[None, None, :],
                axis=-1
            ) / weights.sum()

        else:
            distances_squared = np.mean(
                angles**2, axis=-1
            )

        return np.sqrt(distances_squared)

    # ---------------------------------------------------------
    # Initialize medoids
    # ---------------------------------------------------------

    def _initialize_medoids(self, D, rng):

        n_samples = len(D)

        medoids = [
            rng.integers(n_samples)
        ]

        # Farthest-first initialization
        min_distances = D[:, medoids[0]].copy()

        for _ in range(1, self.n_clusters):

            next_medoid = np.argmax(min_distances)

            medoids.append(next_medoid)

            min_distances = np.minimum(
                min_distances,
                D[:, next_medoid]
            )

        return np.asarray(medoids)

    # ---------------------------------------------------------
    # Fit
    # ---------------------------------------------------------

    def fit(self, X):

        X = self._validate_X(X)

        n_samples = len(X)

        if not 2 <= self.n_clusters < n_samples:
            raise ValueError(
                "n_clusters must be between 2 and n_samples - 1."
            )

        rng = np.random.default_rng(self.random_state)

        # Precompute all pairwise distances
        D = self._distance_matrix(X)

        medoids = self._initialize_medoids(D, rng)

        labels = None

        for iteration in range(self.max_iter):

            # Assign samples to nearest medoid
            distances = D[:, medoids]

            new_labels = np.argmin(
                distances, axis=1
            )

            new_medoids = medoids.copy()

            # Update medoids
            for cluster_id in range(self.n_clusters):

                members = np.where(
                    new_labels == cluster_id
                )[0]

                if len(members) == 0:
                    continue

                # Select member minimizing total intra-cluster distance
                intra_distances = D[
                    np.ix_(members, members)
                ]

                costs = intra_distances.sum(axis=1)

                new_medoids[cluster_id] = members[
                    np.argmin(costs)
                ]

            if np.array_equal(new_medoids, medoids):
                break

            medoids = new_medoids

        # Final assignments
        distances = D[:, medoids]
        labels = np.argmin(distances, axis=1)

        self._medoid_indices = medoids
        self._medoids = X[medoids].copy()
        self._X_train = X.copy()

        return self

    # ---------------------------------------------------------
    # Predict
    # ---------------------------------------------------------

    def predict(self, X):

        if self._medoids is None:
            raise RuntimeError(
                "Call .fit() before .predict()."
            )

        X = self._validate_X(X)

        distances = self._distance_matrix(
            X, self._medoids
        )

        return np.argmin(distances, axis=1)

    # ---------------------------------------------------------
    # Silhouette
    # ---------------------------------------------------------

    
    def silhouette(
        self,
        X: np.ndarray,
        labels: np.ndarray,
    ) -> float:

        X = self._validate_X(X)
        labels = np.asarray(labels)

        if len(X) != len(labels):
            raise ValueError("X and labels must have equal lengths.")

        n_clusters = len(np.unique(labels))

        if n_clusters < 2 or n_clusters >= len(X):
            return float("nan")

        D = self._distance_matrix(X)

        # Ensure numerical symmetry
        D = (D + D.T) / 2.0
        np.fill_diagonal(D, 0.0)

        return float(
            silhouette_score(
                D,
                labels,
                metric="precomputed"
            )
        )

           
    

    # ---------------------------------------------------------
    # Save
    # ---------------------------------------------------------

    def save(self, out_dir: Path, stem: str) -> Path:

        if self._medoids is None:
            raise RuntimeError(
                "Fit the model before saving."
            )

        out_dir.mkdir(parents=True, exist_ok=True)

        path = out_dir / (
            f"{stem}_quaternion_kmedoids.pkl"
        )

        with path.open("wb") as file:
            pickle.dump(self, file)

        return path
# ------------------------------------------------------------------- #
# Cluster evaluator
# ------------------------------------------------------------------- #
@dataclass
class ClusterEval:
    """Per-cluster evaluation metrics."""
    cluster_id: int
    size: int
    dominant_label: Any
    precision: float
    recall: float
    label_counts: Dict[Any, int] = field(default_factory=dict)


class BaseClusterEvaluator(ABC):
    """Shared cluster evaluation workflow and reporting."""

    y_true_file_type = "npy"

    def __init__(
        self,
        y_true: Any,
        min_cluster_size: int = 5,
        precision_thr: float = 0.5,
        recall_thr: float = 0.5,
    ):
        self.y_true = self._load_y_true(y_true)
        self.min_cluster_size = min_cluster_size
        self.precision_thr = precision_thr
        self.recall_thr = recall_thr
        self.all_clusters: List[ClusterEval] = []
        self.valid_clusters: List[ClusterEval] = []
      


    def _load_y_true(self, y_true: Any) -> Any:
        if not isinstance(y_true, (str, Path)):
            return y_true

        path = Path(y_true)
        if self.y_true_file_type == "npy":
            return np.load(path, allow_pickle=False)
        if self.y_true_file_type == "json":
            with path.open("r", encoding="utf-8") as file:
                return json.load(file)
        raise ValueError(
            f"Unsupported y_true_file_type: {self.y_true_file_type!r}"
        )

    @abstractmethod
    def _evaluate_one(self, cluster_labels: np.ndarray, cid: int) -> ClusterEval:
        """Return metrics for one cluster."""
        ...

    def evaluate(self, cluster_labels: np.ndarray) -> None:
        """Populate ``self.all_clusters`` and ``self.valid_clusters``."""
        self.all_clusters = [
            self._evaluate_one(cluster_labels, int(cid))
            for cid in np.unique(cluster_labels)
        ]
        self.valid_clusters = [
            cluster
            for cluster in self.all_clusters
            if cluster.size >= self.min_cluster_size
            and cluster.precision >= self.precision_thr
            and cluster.recall >= self.recall_thr
        ]

    def summary(self) -> str:
        """Plain-text table that you can ``print``."""
        lines = [
            "\n=== ALL CLUSTERS (sorted by precision) ===",
            f"{'ID':>4} {'Prec.':>6} {'Rec.':>6} {'Size':>5} Dominant (* = valid)",
            "-" * 44,
        ]
        valid_cluster_ids = {cluster.cluster_id for cluster in self.valid_clusters}
        for cluster in sorted(
            self.all_clusters, key=lambda item: item.precision, reverse=True
        )[:10]:
            marker = " *" if cluster.cluster_id in valid_cluster_ids else ""
            lines.append(
                f"{cluster.cluster_id:>4} {cluster.precision:6.3f} "
                f"{cluster.recall:6.3f} {cluster.size:5d} "
                f"{cluster.dominant_label}{marker}"
            )

        if self.valid_clusters:
            avg_prec = np.mean([cluster.precision for cluster in self.valid_clusters])
            avg_rec = np.mean([cluster.recall for cluster in self.valid_clusters])
        else:
            avg_prec = avg_rec = 0.0

        valid_frame_count = sum(cluster.size for cluster in self.valid_clusters)
        all_frame_count = sum(cluster.size for cluster in self.all_clusters)
        valid_frame_ratio = (
            valid_frame_count / all_frame_count if all_frame_count else 0.0
        )

        lines.extend(
            [
                "\n=== VALID-CLUSTER SUMMARY ===",
                f"Requested clusters   : {len(self.all_clusters)}",
                f"Valid clusters found : {len(self.valid_clusters)}",
                f"Frames in valid      : {valid_frame_count} ({valid_frame_ratio:.1%})",
                f"Avg precision (valid): {avg_prec:.4f}",
                f"Avg recall (valid)   : {avg_rec:.4f}",
            ]
        )
        return "\n".join(lines)

    def as_dict(self) -> Dict[str, Any]:
        """JSON-serialisable representation (handy for logging)."""
        return {
            "all_clusters": [asdict(cluster) for cluster in self.all_clusters],
            "valid_clusters": [asdict(cluster) for cluster in self.valid_clusters],
        }

class ClusterEvaluator(BaseClusterEvaluator):
    """Compute precision/recall per cluster using the dominant label."""

    def _evaluate_one(self, cluster_labels: np.ndarray, cid: int) -> ClusterEval:
        mask = cluster_labels == cid
        size = int(mask.sum())
        y_true = np.asarray(self.y_true)
        labeled_mask = np.array([label not in (-1, "-1") for label in y_true])
        labeled_cluster_mask = mask & labeled_mask
        labeled_size = int(labeled_cluster_mask.sum())

        if labeled_size < self.min_cluster_size:
            return ClusterEval(
                cluster_id=cid,
                size=size,
                dominant_label=None,
                precision=0.0,
                recall=0.0,
                label_counts={},
            )

        labels, counts = np.unique(y_true[labeled_cluster_mask], return_counts=True)
        dominant = labels[np.argmax(counts)]
        tp = int(counts.max())
        fp = labeled_size - tp
        fn = int((y_true[labeled_mask] == dominant).sum()) - tp
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        label_counts = dict(zip(labels, counts.astype(int)))

        return ClusterEval(
            cluster_id=cid,
            size=size,
            dominant_label=dominant,
            precision=precision,
            recall=recall,
            label_counts=label_counts,
        )

class ClusterEvaluatorMultiCat(BaseClusterEvaluator):
    """Compute precision/recall per cluster using the dominant label."""

    def _evaluate_one(self, cluster_labels: np.ndarray, cid: int) -> ClusterEval:
        mask = cluster_labels == cid
        size = int(mask.sum())

        if size < self.min_cluster_size:
            return ClusterEval(
                cluster_id=cid,
                size=size,
                dominant_label=None,
                precision=0.0,
                recall=0.0,
                label_counts={},
            )

        labels, counts = np.unique(self.y_true[mask], return_counts=True)
        dominant = labels[np.argmax(counts)]
        tp = int(counts.max())
        fp = size - tp
        fn = int((self.y_true == dominant).sum()) - tp
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        label_counts = dict(zip(labels, counts.astype(int)))

        return ClusterEval(
            cluster_id=cid,
            size=size,
            dominant_label=dominant,
            precision=precision,
            recall=recall,
            label_counts=label_counts,
        )





