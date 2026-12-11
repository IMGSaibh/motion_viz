import numpy as np
from typing import Tuple
from sklearn.preprocessing import StandardScaler

# --------------------------------------------------------------------------- #
# Helper – simple wrapper around StandardScaler (kept public for re‑use)
# --------------------------------------------------------------------------- #
def removeJointsFromFeatures(joints_flat):
    joints_flat = np.delete(
        joints_flat,
        [
            0, 1, 2, 3,       # Joint 0
            28,29,30,31,   # Joint 7
            48, 49, 50, 51,     
            84,85,86,87,
            88, 89, 90, 91,    
            104,105,106,107, 
            108, 109, 110, 111   # Joint 27
        ],
        axis=1
    )
    return joints_flat

def posture_distance(p1, p2, weights=None):
    """
    p1, p2: (n_joints, 4)
    """
    distances = quaternion_distance(p1, p2)

    if weights is not None:
        distances = distances * weights

    return np.sum(distances ** 2)

def quaternion_distance(q1, q2):
    """
    Geodesic distance between two quaternions.
    Assumes quaternion format [w, x, y, z].
    """
    q1 = q1 / np.linalg.norm(q1, axis=-1, keepdims=True)
    q2 = q2 / np.linalg.norm(q2, axis=-1, keepdims=True)

    dot = np.sum(q1 * q2, axis=-1)
    dot = np.clip(np.abs(dot), 0.0, 1.0)

    return 2.0 * np.arccos(dot)

def one_hot_encode_labels(df, max_length, column="LABEL"):
    def encode_cell(cell):
        return [
            # -1 to match feature id with array index
            np.eye(max_length, dtype=int)[np.array(labels) - 1].sum(axis=0)
            for labels in cell
        ]

    df = df.copy()
    df["ONEHOT"] = df[column].apply(encode_cell)
    return df
    
def redo_one_hot(arr, dimension, length):
    arr = np.array(arr).reshape(length, dimension)
    return tuple(np.argmax(row) + 1 for row in arr)

    
def scale_data(X: np.ndarray) -> Tuple[np.ndarray, StandardScaler]:
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)
    return X_scaled, scaler