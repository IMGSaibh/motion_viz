import npyjs from 'npyjs';
import * as THREE from 'three';
import { Text } from 'troika-three-text';
import { JointCoordsystemLocal } from '@/threeJS/components/JointCoordSystemLocal';
import { SMPL_loader } from '@/threeJS/motion_loader/smpl_loader';

type HierarchyTuple = [number, number];

export interface SkeletonData {
  hierarchy: HierarchyTuple[];
  joints: unknown[];
}

/**
 * Loads NPY joint-position data and builds its Three.js skeleton representation.
 *
 * The loader owns the NPY scene group, generated joints, bones, labels, and their GPU
 * resources. It converts transport data into scene objects and applies a requested frame
 * to those objects. Playback timing and user controls belong in `NPY_Player`; React state
 * and backend orchestration belong in hooks, containers, or managers. Implement changes
 * to NPY parsing, skeleton topology, joint visualization, or per-frame pose application
 * here, and release every newly owned Three.js resource in `dispose()`.
 */
export class NPY_loader {
  private readonly smpl_loader: SMPL_loader;
  private readonly load_controller = new AbortController();
  npy_motion: THREE.Group;
  numpy_data: any;
  currentFrame: number;
  frameCount: number;
  jointCount: number;
  joints: THREE.Mesh[];
  npy_skeleton: any[];
  elapsed: number;
  speed: number;
  fps: number;
  joint_size: number;
  scene: THREE.Scene;
  joint_indices_names: Text[] = [];
  joint_indices_names_text = new THREE.Group();

  // joint_coordsystem_local: JointCoordsystemLocal | null;
  // joint_orientations: any[];

  constructor(scene: THREE.Scene) {
    this.smpl_loader = new SMPL_loader(scene);
    this.npy_motion = new THREE.Group();
    this.npy_motion.name = 'npy_motion';

    this.numpy_data = null;
    this.currentFrame = 0;
    this.frameCount = 0;
    this.jointCount = 0;
    this.joints = [];
    this.npy_skeleton = [];
    this.elapsed = 0;
    this.speed = 1.0;
    this.fps = 60;
    this.joint_size = 0.02;
    this.scene = scene;
    this.joint_indices_names = [];
    this.joint_indices_names_text = new THREE.Group();
    // this.joint_coordsystem_local = null;
    // this.joint_orientations = [];
  }

  async load_npy_animation(file_url: string) {
    const loader = new npyjs();
    const response = await fetch(file_url, { signal: this.load_controller.signal });
    if (!response.ok) throw new Error(`Motion request failed: ${response.status}`);
    const arrayBuffer = await response.arrayBuffer();
    this.load_controller.signal.throwIfAborted();
    const parsed_npy = loader.parse(arrayBuffer);

    this.npy_motion.name = file_url;
    this.numpy_data = parsed_npy.data;
    const [frameCount, jointCount, _] = parsed_npy.shape;
    this.frameCount = frameCount;
    this.jointCount = jointCount;

    // An optional baked mesh accompanies the original motion without changing its identity.
    try {
      const meshFps = await this.smpl_loader.load(
        file_url.replace(/\.npy$/i, '.smpl.json'),
        frameCount,
        this.load_controller.signal,
      );
      this.load_controller.signal.throwIfAborted();
      if (meshFps !== null) this.fps = meshFps;
    } catch (error) {
      this.smpl_loader.dispose();
      throw error;
    }

    this.joint_indices_names = Array.from({ length: jointCount }, () => new Text());

    // // TODO: uncomment to use this
    // this.joint_orientations = Array.from({ length: this.jointCount }, () => ({
    //   position:   [0, 0, 0],
    //   quaternion: [0, 0, 0, 1]
    // }));
    this.scene.add(this.npy_motion);
  }

  async create_skeleton(skeletonPath: string, renderer = null) {
    const response = await fetch(skeletonPath, { signal: this.load_controller.signal });
    if (!response.ok) throw new Error(`Skeleton request failed: ${response.status}`);
    const skeleton_json = await response.json();
    this.load_controller.signal.throwIfAborted();
    this._create_joints();
    this._create_bones(skeleton_json);
    this.update_skeleton(0);
  }

  _create_joints() {
    const material = new THREE.MeshStandardMaterial({ color: 0x000000 });

    for (let i = 0; i < this.jointCount; i++) {
      const geom = new THREE.SphereGeometry(this.joint_size, 8, 8);
      const sphere = new THREE.Mesh(geom, material);
      this.npy_motion.add(sphere);
      this.joints.push(sphere);

      this.joint_indices_names[i].text = String(i);
      this.joint_indices_names[i].fontSize = 0.02;
      this.joint_indices_names[i].anchorX = 'center';
      this.joint_indices_names[i].anchorY = 'middle';
      this.joint_indices_names[i].color = 0x000000;
      this.joint_indices_names[i].sync(); // Important
      this.joint_indices_names_text.add(this.joint_indices_names[i] as unknown as THREE.Object3D);
      this.joint_indices_names_text.name = 'joint_indices_text';
    }

    this.scene.add(this.joint_indices_names_text);

    // this.joint_coordsystem_local = new JointCoordsystemLocal(this.scene, this.jointCount, { axesSize: 10 });
  }

  _create_bones(skeleton: any, renderer: THREE.WebGLRenderer | null = null) {
    const boneGeometry = new THREE.CylinderGeometry(0.01, 0.01, 0.5, 8);
    const boneMaterial = new THREE.MeshNormalMaterial({
      // wireframe: true,
    });

    // const boneMaterial = new THREE.MeshBasicMaterial({
    //   color: 0xff0000,
    //   wireframe: true,
    // });

    // const jointGraph = skeleton;
    if (!skeleton || !Array.isArray(skeleton)) {
      console.error('ERROR: Skeleton JSON is not a valid joint array!');
      return;
    }

    // Rebuild the NPY skeleton from the parent-child graph.
    this.npy_skeleton = [];

    for (const joint of skeleton) {
      const childIdx = joint.id;
      const parentIdx = joint.pid;

      // Parent -1 is the root; skip it when creating bones
      if (parentIdx === -1) continue;

      const bone = new THREE.Mesh(boneGeometry, boneMaterial);
      bone.matrixAutoUpdate = false;

      this.npy_motion.add(bone);

      // Store exactly what update_skeleton() expects
      this.npy_skeleton.push({
        childIdx,
        parentIdx,
        parentJoint: null, // No longer needed
        childJoint: null, // No longer needed
        bone,
      });
    }
  }

  has_smpl_mesh(): boolean {
    return this.smpl_loader.has_mesh();
  }

  set_mesh_opacity(opacity: number): void {
    this.smpl_loader.set_opacity(opacity);
  }

  set_mesh_wireframe(enabled: boolean): void {
    this.smpl_loader.set_wireframe(enabled);
  }

  set_visibility(mesh_visible: boolean, skeleton_visible: boolean): void {
    this.smpl_loader.set_visible(mesh_visible);
    this.npy_motion.visible = skeleton_visible;
    this.joint_indices_names_text.visible = skeleton_visible;
  }

  update_skeleton(frameIdx: number) {
    this.smpl_loader.update(frameIdx);
    const y_axis = new THREE.Vector3(0, 1, 0);
    const direction = new THREE.Vector3();
    const middle_point = new THREE.Vector3();

    const base = frameIdx * this.jointCount * 7;
    for (let i = 0; i < this.jointCount; i++) {
      const x = this.numpy_data[base + i * 7 + 0];
      const y = this.numpy_data[base + i * 7 + 1];
      const z = this.numpy_data[base + i * 7 + 2];
      this.joints[i].position.set(x, y, z);

      this.joint_indices_names[i].position.set(x, y + this.joint_size * 2.2, z);
      // // jointAxisPoint is a reference to the position of the joint axis orientation
      // // TODO: uncomment to use this
      // const jointAxisPoint = this.joint_orientations[i].position;
      // jointAxisPoint[0] = x;
      // jointAxisPoint[1] = y;
      // jointAxisPoint[2] = z;
    }

    for (const elem of this.npy_skeleton) {
      const start = this.joints[elem.parentIdx].position;
      const end = this.joints[elem.childIdx].position;

      // Align each bone cylinder from its parent toward its child.
      direction.subVectors(end, start);
      const length = direction.length();
      direction.normalize();

      middle_point.addVectors(start, end).multiplyScalar(0.5);

      elem.bone.position.copy(middle_point);
      elem.bone.quaternion.setFromUnitVectors(y_axis, direction);

      // Only the cylinder height changes; its radius remains constant.
      elem.bone.scale.set(1, length, 1);
      elem.bone.updateMatrix();

      // // jointAxisPoint is a reference to the quaternion of the joint axis orientation
      // // TODO: uncomment to use this
      // const quat = new THREE.Quaternion().setFromUnitVectors(y_axis, direction);
      // const q = this.joint_orientations[elem.childIdx].quaternion;
      // q[0] = quat.x;
      // q[1] = quat.y;
      // q[2] = quat.z;
      // q[3] = quat.w;
    }

    // // TODO: uncomment to use this
    // this.joint_coordsystem_local!.update(this.joint_orientations);
  }

  dispose() {
    this.load_controller.abort();
    this.smpl_loader.dispose();
    if (!this.npy_motion) return;

    // Release GPU resources owned by this loader.
    this.npy_motion.traverse((obj) => {
      if (obj instanceof THREE.Mesh) {
        obj.geometry.dispose();
        if (Array.isArray(obj.material)) {
          obj.material.forEach((m) => m.dispose());
        } else {
          obj.material.dispose();
        }
      }
    });

    this.npy_motion.clear();
    this.scene.remove(this.npy_motion);
    this.scene.remove(this.joint_indices_names_text);

    // // TODO: uncomment to use this
    // this.joint_coordsystem_local!.dispose();
  }
}
