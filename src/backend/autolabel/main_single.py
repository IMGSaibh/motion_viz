from __future__ import annotations

import argparse
import json
from statistics import fmean, pstdev
from pathlib import Path
from typing import Any

from backend.autolabel.al_clusterer import (
    AutoEncoderReducer,
    KMeansClusterer,
    QuaternionPCAReducer,
)
from backend.autolabel.al_label_load import LabelLoader
from backend.autolabel.perform_data_clustering import PerformClustering


def main(config: dict[str, Any]) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    label_root = Path(config.get("label_root", repo_root / "data" / "labels"))
    motion_root = Path(config.get("motion_root", repo_root / "data" / "npy"))
    cache_root = Path(config.get("cache_root", label_root))
    models_root = Path(config.get("models_root", Path(__file__).resolve().parent / "models"))
    filenames = [
        (repo_root / filename).resolve() if not Path(filename).is_absolute() else Path(filename)
        for filename in config["filenames"]
    ]

    loader = LabelLoader(cache_root=cache_root, label_root=label_root, motion_root=motion_root)
    loaded_files = loader.load(filenames, labelled_only=True)
    X, y = loader.get_data(loaded_files)

    loaded_files = loader.load(filenames, labelled_only=False)
    X_all, _ = loader.get_data(loaded_files)
    
    experiment = PerformClustering(
        filenames=filenames,
        X=X,
        y=y,
        X_all=X_all,
        label_root=label_root,
        motion_root=motion_root,
        cache_root=cache_root,
        models_root=models_root,
    )

    use_pca = config["use_pca"]
    pca_components = config["pca_components"]
    autoencoder_config = config["autoencoder_config"]
    kmeans_n_clusters = config["kmeans_n_clusters"]
    min_cluster_size = config["min_cluster_size"]
    precision_threshold = config["precision_threshold"]
    recall_threshold = config["recall_threshold"]
    random_state_base = config["random_state"]
    n_repeats = config["n_repeats"]

    reducer_type = "PCA" if use_pca else "AutoEncoder"
    reducer_parameters = (
        {"n_components": pca_components} if use_pca else autoencoder_config
    )
    trial_results = []

    for repeat in range(n_repeats):
        print(f"--- Repeat No.{repeat}")
        random_state = random_state_base + repeat
        parameters = {
            **reducer_parameters,
            "random_state": random_state,
        }
        if use_pca:
            print(f"--- Using PCA")
            reducer = QuaternionPCAReducer(**parameters)
        else:
            print(f"--- Using AE")
            reducer = AutoEncoderReducer(**parameters)
  
        clusterer = KMeansClusterer(
            n_clusters=kmeans_n_clusters,
            random_state=random_state,
        )
        print(f"--- Clustering {kmeans_n_clusters} clusters")
        try:
            result = experiment.run(
                reducer,
                clusterer,
                min_cluster_size=min_cluster_size,
                precision_threshold=precision_threshold,
                recall_threshold=recall_threshold,
            )
        except (ValueError, RuntimeError) as error:
            print(f"Failed repeat {repeat + 1}/{n_repeats}: {error}")
            continue

        trial_results.append(result)
        print(f"--- Completed repeat {repeat + 1}/{n_repeats}: {result['config_name']}")

    if len(trial_results) != n_repeats:
        raise RuntimeError(
            f"--- Completed {len(trial_results)}/{n_repeats} repeats; "
            "cannot calculate a complete summary"
        )

    metrics = ("silhouette", "valid_clusters", "valid_frame_ratio")
    means = {
        metric: fmean(result[metric] for result in trial_results)
        for metric in metrics
    }
    deviations = {
        metric: pstdev(result[metric] for result in trial_results)
        for metric in metrics
    }
    print(
        f"\n--- {reducer_type}={reducer_parameters}, "
        f"\n--- KMeans={kmeans_n_clusters}, n={n_repeats}: "
        f"\n--- silhouette={means['silhouette']:.4f} +/- "
        f"{deviations['silhouette']:.4f}, "
        f"\n--- valid_clusters={means['valid_clusters']:.2f} +/- "
        f"{deviations['valid_clusters']:.2f}, "
        f"\n--- valid_frame_ratio={means['valid_frame_ratio']:.1%} +/- "
        f"{deviations['valid_frame_ratio']:.1%}"
    )



if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run one configured clustering experiment.")
    parser.add_argument("--config", required=True, type=Path, help="Path to a JSON configuration file")
    with parser.parse_args().config.open(encoding="utf-8") as config_file:
        main(json.load(config_file))