import * as THREE from 'three';
import { BVHLoader } from 'three/examples/jsm/loaders/BVHLoader.js';

/**
 * Loads BVH motion data and creates the Three.js objects needed to animate it.
 *
 * This class owns the BVH scene group, skeleton helper, mixer, and animation action. It
 * exposes frame metadata to `BVH_Player`, while playback timing and seeking stay in that
 * player. React code should reach this loader through the engine layer. Add BVH parsing,
 * scene setup, or resource-lifecycle changes here and update `dispose()` for every newly
 * owned Three.js resource.
 */
export class BVH_loader {
  private bvh_loader: BVHLoader;
  private bvh_motion: THREE.Group;
  private skeletonHelper: THREE.SkeletonHelper | null;
  public clipAction: THREE.AnimationAction | null;
  public frameCount: number;
  private frameTime: number;
  private duration: number;
  public mixer: THREE.AnimationMixer | null;
  public fps: number;
  private scene: THREE.Scene;

  constructor(scene: THREE.Scene) {
    this.bvh_loader = new BVHLoader();
    this.bvh_motion = new THREE.Group();
    this.bvh_motion.name = 'bvh_motion';
    this.skeletonHelper = null;
    this.clipAction = null;
    this.frameCount = 0;
    this.frameTime = 0;
    this.duration = 0;
    this.mixer = null;
    this.fps = 0;
    this.scene = scene;
  }

  async load_bvh_motion(fileUrl: string) {
    const result = await this.bvh_loader.loadAsync(fileUrl);

    this.bvh_motion.name = fileUrl;
    const track = result.clip.tracks[0];
    this.frameCount = track.times.length;
    this.frameTime = track.times[1] - track.times[0];
    this.duration = this.frameCount * this.frameTime;
    this.fps = 1 / this.frameTime;

    this.skeletonHelper = new THREE.SkeletonHelper(result.skeleton.bones[0]);
    this.bvh_motion.add(result.skeleton.bones[0]);
    this.bvh_motion.add(this.skeletonHelper);

    this.mixer = new THREE.AnimationMixer(result.skeleton.bones[0]);
    this.clipAction = this.mixer.clipAction(result.clip);
    this.scene.add(this.bvh_motion);
  }

  set_skeleton_visible(visible: boolean): void {
    if (this.skeletonHelper) this.skeletonHelper.visible = visible;
  }

  dispose() {
    if (!this.bvh_motion) return;

    if (this.mixer) {
      this.mixer.stopAllAction();
      this.mixer = null;
    }

    // Release GPU resources owned by this loader.
    this.bvh_motion.traverse((obj) => {
      if ((obj as THREE.Mesh).isMesh) {
        const mesh = obj as THREE.Mesh;
        mesh.geometry.dispose();
        if (Array.isArray(mesh.material)) {
          mesh.material.forEach((m) => m.dispose());
        } else {
          mesh.material.dispose();
        }
      }
    });

    this.bvh_motion.clear();
    this.scene.remove(this.bvh_motion);
    this.clipAction = null;
    this.skeletonHelper = null;
  }
}
