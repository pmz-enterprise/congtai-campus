"""Registered source-image rays in the current right-handed campus frame."""
from pathlib import Path
import hashlib
import json
import numpy as np
import pycolmap

ROOT = Path(__file__).resolve().parents[1]


class CampusSources:
    def __init__(self):
        self.frame = json.loads((ROOT / 'src/data/reconstructed-frame.json').read_text())
        self.transform = self.frame['transform']['rawToCampus']
        self.scale = self.transform['scale']
        self.rotation = np.asarray(self.transform['rotation'])
        self.translation = np.asarray(self.transform['translation'])
        assert self.scale > 0 and np.linalg.det(self.rotation) > .999
        self.source_model = 'artifacts/group-sfm/aerial-campus-coarse/models/0'
        self.reconstruction = pycolmap.Reconstruction(ROOT / self.source_model)
        self.images = {i.name: i for i in self.reconstruction.images.values()}

    def image(self, seconds):
        return self.images[f'aerial_f{round(seconds * 25):07d}.jpg']

    def path(self, seconds):
        return ROOT / 'artifacts/group-sfm/aerial-campus-coarse/images' / self.image(seconds).name

    def unproject(self, seconds, pixels, height=0):
        image = self.image(seconds)
        cam = self.reconstruction.cameras[image.camera_id]
        pixels = np.asarray(pixels, dtype=float).reshape(-1, 2)
        rays = np.c_[cam.cam_from_img(pixels), np.ones(len(pixels))]
        rays = rays @ image.cam_from_world().rotation.matrix() @ self.rotation.T
        center = self.scale * (self.rotation @ image.projection_center()) + self.translation
        distances = (height - center[1]) / rays[:, 1]
        if not np.isfinite(distances).all() or (distances <= 0).any():
            raise ValueError('Invalid ground intersection in the actual registered camera')
        return (center + distances[:, None] * rays)[:, [0, 2]]

    def project(self, seconds, points, height=0):
        points = np.asarray(points, dtype=float).reshape(-1, 2)
        campus = np.c_[points[:, 0], np.full(len(points), height), points[:, 1]]
        raw = (campus - self.translation) @ self.rotation / self.scale
        image = self.image(seconds)
        pose = image.cam_from_world()
        camera_points = raw @ pose.rotation.matrix().T + pose.translation
        return self.reconstruction.cameras[image.camera_id].img_from_cam(camera_points)

    def snapshot(self, seconds):
        image = self.image(seconds)
        camera = self.reconstruction.cameras[image.camera_id]
        return dict(image=image.name, seconds=seconds, imageSha256=hashlib.sha256(self.path(seconds).read_bytes()).hexdigest(),
                    imageId=int(image.image_id), cameraId=int(image.camera_id), cameraModel=camera.model_name,
                    parameters=camera.params.tolist(), width=camera.width, height=camera.height,
                    camFromWorld=image.cam_from_world().matrix().tolist())
