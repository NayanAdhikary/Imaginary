import cv2
import numpy as np

def test_solve_pnp():
    # Simulated 2D points from a straight-looking face
    # Image size: 640x480
    # Nose tip (1): 320, 240
    # Chin (152): 320, 340
    # Left eye (33): 250, 190
    # Right eye (263): 390, 190
    # Left mouth (61): 270, 290
    # Right mouth (291): 370, 290
    
    face_2d = np.array([
        [320, 240], # Nose
        [320, 340], # Chin
        [250, 190], # Left eye
        [390, 190], # Right eye
        [270, 290], # Left mouth
        [370, 290]  # Right mouth
    ], dtype=np.float64)
    
    # Original buggy 3D model
    face_3d_old = np.array([
        [0.0, 0.0, 0.0],
        [0.0, -330.0, -65.0],
        [-225.0, 170.0, -135.0],
        [225.0, 170.0, -135.0],
        [-150.0, -150.0, -125.0],
        [150.0, -150.0, -125.0]
    ], dtype=np.float64)

    # Fixed 3D model
    face_3d_new = np.array([
        [0.0, 0.0, 0.0],
        [0.0, 330.0, -65.0],
        [-225.0, -170.0, -135.0],
        [225.0, -170.0, -135.0],
        [-150.0, 150.0, -125.0],
        [150.0, 150.0, -125.0]
    ], dtype=np.float64)
    
    img_w = 640
    img_h = 480
    focal_length = 1 * img_w
    cam_matrix = np.array([
        [focal_length, 0, img_w / 2],
        [0, focal_length, img_h / 2],
        [0, 0, 1]
    ], dtype=np.float64)
    dist_coeffs = np.zeros((4, 1), dtype=np.float64)
    
    def get_angles(f3d):
        success, rot_vec, trans_vec = cv2.solvePnP(f3d, face_2d, cam_matrix, dist_coeffs)
        rmat, jac = cv2.Rodrigues(rot_vec)
        angles, _, _, _, _, _ = cv2.RQDecomp3x3(rmat)
        return angles

    print("Old Model Angles:", get_angles(face_3d_old))
    print("New Model Angles:", get_angles(face_3d_new))

if __name__ == '__main__':
    test_solve_pnp()
