import { PerspectiveCamera, WebGLRenderer, Scene } from 'three';
import { BVH_loader } from '@/threeJS/motion_loader/bvh_loader';
import { FBX_Loader } from '@/threeJS/motion_loader/fbx_loader';
import { NPY_loader } from '@/threeJS/motion_loader/npy_loader';
import { BVH_Player } from '@/threeJS/motion_player/bvh_player';
import { NPY_Player } from '@/threeJS/motion_player/npy_player';
import { FBX_Player } from '@/threeJS/motion_player/fbx_player';
import { Loop } from '@/threeJS/system/loop';
import { Resizer } from '@/threeJS/system/resizer';
import { createScene } from '@/threeJS/components/scene';
import { createCamera } from '@/threeJS/components/camera';
import { createRenderer } from '@/threeJS/system/renderer';
import { createOrbitControls } from '@/threeJS/components/orbitcontrol';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { api_get_base_url } from '@/utils/api_url';
import Utils from '@/threeJS/utils';

/**
 * Manager that owns the application's Three.js runtime and isolates it from React.
 *
 * The engine creates the scene, camera, renderers, controls, and central update loop. It
 * also selects the matching loader/player pair for each supported motion format and
 * exposes one format-independent playback API to containers and hooks. New motion formats
 * are wired into the application here after their parsing and playback behavior have been
 * implemented in dedicated loader and player classes. React UI state must remain outside
 * this class, while all engine-owned resources must be released through its cleanup path.
 */
export class ThreeJSEngine {
  // Exactly one loader/player pair is active. The manager hides format-specific behavior from React.
  private npy_loader: NPY_loader | null;
  private npy_player: NPY_Player | null;

  private bvh_loader: BVH_loader | null;
  private bvh_player: BVH_Player | null;

  private fbx_loader: FBX_Loader | null;
  private fbx_player: FBX_Player | null;

  private mesh_visible = true;
  private mesh_wireframe = false;
  private mesh_opacity = 1;
  private skeleton_visible = true;

  private scene: Scene;
  private renderer: WebGLRenderer;
  private scene_container: HTMLDivElement;
  private camera: PerspectiveCamera;
  private thumbnail_renderer: WebGLRenderer;

  // Orbit controls survive motion changes; cleanup_loop removes every other updatable object.
  private _orbitControls: OrbitControls | null;

  loop: Loop;

  constructor(scene_container: HTMLDivElement) {
    this.npy_player = null;
    this.npy_loader = null;

    this.bvh_loader = null;
    this.bvh_player = null;

    this.fbx_player = null;
    this.fbx_loader = null;

    this.camera = createCamera();
    this.renderer = createRenderer();
    this.scene = createScene();
    this.loop = new Loop(this.camera, this.scene, this.renderer);
    this.scene_container = scene_container;
    this.scene_container.append(this.renderer.domElement);

    const orbitControls = createOrbitControls(this.camera, this.renderer);
    this._orbitControls = orbitControls;
    this.loop.updatables.push(orbitControls);
    const resizer = new Resizer(scene_container, this.camera, this.renderer);

    this.thumbnail_renderer = new WebGLRenderer({ preserveDrawingBuffer: true, alpha: true });
    this.thumbnail_renderer.setSize(260, 190, false);
  }

  start_engine_cycle() {
    this.loop.start();
  }

  stop_engine_cycle() {
    this.loop.stop();
  }

  async load_motionfile_and_player(relativ_file_url: string | null) {
    if (!relativ_file_url) {
      console.log('no motion file selected');
      return;
    }
    // const fileUrl = `http://localhost:8000/data/${file_extension}/${filename}`;
    const fileUrl = api_get_base_url(`${relativ_file_url}`);
    const file_extension = relativ_file_url.split('.').pop();

    // Loaders own scene objects and parsing; players expose a common playback contract to this manager.
    switch (file_extension) {
      case 'bvh':
        this.bvh_loader = new BVH_loader(this.scene);
        await this.bvh_loader.load_bvh_motion(fileUrl);
        this.bvh_player = new BVH_Player(this.bvh_loader);
        this.loop.updatables.push(this.bvh_player.bvh_player_object);
        break;

      case 'fbx':
        this.fbx_loader = new FBX_Loader(this.scene);
        await this.fbx_loader.load_fbx_animation(fileUrl);
        this.fbx_player = new FBX_Player(this.fbx_loader);
        this.loop.updatables.push(this.fbx_player.fbx_player_object);
        break;

      case 'npy':
        const loader = new NPY_loader(this.scene);
        this.npy_loader = loader;
        try {
          await loader.load_npy_animation(fileUrl);
          const skeletonPath = fileUrl.replace('/data/npy/', '/data/skeletons/').replace(/\.npy$/i, '.json');
          await loader.create_skeleton(skeletonPath);
          this.npy_player = new NPY_Player(loader);
          this.loop.updatables.push(this.npy_player.npy_player_object);
        } catch (error) {
          loader.dispose();
          if (this.npy_loader === loader) this.npy_loader = null;
          throw error;
        }
        break;
    }
    this.set_motion_visibility(this.mesh_visible, this.skeleton_visible);
    this.set_mesh_wireframe(this.mesh_wireframe);
    this.set_mesh_opacity(this.mesh_opacity);
  }

  has_smpl_mesh(): boolean {
    return this.npy_loader?.has_smpl_mesh() ?? false;
  }

  set_mesh_opacity(opacity: number): void {
    if (!Number.isFinite(opacity)) return;
    this.mesh_opacity = Math.max(0, Math.min(1, opacity));
    this.npy_loader?.set_mesh_opacity(this.mesh_opacity);
  }

  set_mesh_wireframe(enabled: boolean): void {
    this.mesh_wireframe = enabled;
    this.npy_loader?.set_mesh_wireframe(enabled);
  }

  set_motion_visibility(mesh_visible: boolean, skeleton_visible: boolean): void {
    this.mesh_visible = mesh_visible;
    this.skeleton_visible = skeleton_visible;
    this.npy_loader?.set_visibility(mesh_visible, skeleton_visible);
    this.bvh_loader?.set_skeleton_visible(skeleton_visible);
    if (this.fbx_loader?.skeletonHelper) {
      this.fbx_loader.skeletonHelper.visible = skeleton_visible;
    }
  }

  get_current_player(): NPY_Player | BVH_Player | FBX_Player | null {
    if (this.npy_player) return this.npy_player;
    else if (this.bvh_player) return this.bvh_player;
    else if (this.fbx_player) return this.fbx_player;
    return null;
  }

  async get_thumbnail_for_frame(frame_index: number) {
    if (!this.thumbnail_renderer) {
      this.thumbnail_renderer = new WebGLRenderer({ preserveDrawingBuffer: true, alpha: true });
      this.thumbnail_renderer.setSize(260, 190, false);
    }
    if (this.npy_player)
      return await this.npy_player.render_thumbnail(
        frame_index,
        this.scene,
        this.camera,
        260,
        190,
        this.thumbnail_renderer,
      );
    else if (this.fbx_player)
      return await this.fbx_player.render_thumbnail(
        frame_index,
        this.scene,
        this.camera,
        260,
        190,
        this.thumbnail_renderer,
      );
    else if (this.bvh_player)
      return await this.bvh_player.render_thumbnail(
        frame_index,
        this.scene,
        this.camera,
        260,
        190,
        this.thumbnail_renderer,
      );
    return null;
  }

  is_playing() {
    if (this.npy_player) return this.npy_player.is_playing;
    else if (this.bvh_player) return this.bvh_player.is_playing;
    else if (this.fbx_player) return this.fbx_player.is_playing;
  }

  play_pause() {
    if (this.npy_player) this.npy_player.play_pause();
    else if (this.bvh_player) this.bvh_player.play_pause();
    else if (this.fbx_player) this.fbx_player.play_pause();
  }

  pause() {
    if (this.npy_player) this.npy_player.pause();
    else if (this.bvh_player) this.bvh_player.pause();
    else if (this.fbx_player) this.fbx_player.pause();
  }

  go_to_frame(frame_index: number) {
    if (this.npy_player) this.npy_player.go_to_frame(frame_index);
    else if (this.bvh_player) this.bvh_player.go_to_frame(frame_index);
    else if (this.fbx_player) this.fbx_player.go_to_frame(frame_index);
  }

  get_frame_count(): number {
    if (this.npy_player) return this.npy_player.get_frame_count();
    else if (this.bvh_player) return this.bvh_player.get_frame_count();
    else if (this.fbx_player) return this.fbx_player.get_frame_count();
    return 0;
  }

  get_frame_index() {
    if (this.npy_player) return this.npy_player.get_frame_index();
    else if (this.bvh_player) return this.bvh_player.get_frame_index();
    else if (this.fbx_player) return this.fbx_player.get_frame_index();
    return 0;
  }

  print_scene_components() {
    if (!this.scene || !this.loop || !this.camera) {
      console.log('Scene, loop, or camera is not ready.');
      return;
    }
    Utils.print_scene_components(this.scene, this.loop, this.camera);
  }

  cleanup_player() {
    // Also cancel an in-flight NPY/SMPL load before a player has been created.
    if (this.npy_loader && !this.npy_player) {
      this.npy_loader.dispose();
      this.npy_loader = null;
    }
    // Dispose both playback state and the scene resources created by its matching loader.
    if (this.npy_player) {
      this.npy_player.dispose();
      this.npy_loader?.dispose();
      this.npy_player = null;
      this.npy_loader = null;
    } else if (this.bvh_player) {
      this.bvh_player.dispose();
      this.bvh_loader?.dispose();
      this.bvh_player = null;
    } else if (this.fbx_player) {
      this.fbx_player.dispose();
      this.fbx_loader?.dispose();
      this.fbx_player = null;
    }
  }

  cleanup_loop() {
    this.loop.updatables = this.loop.updatables.filter((obj) => obj === this._orbitControls);
  }

  cleanup_thumbnail_render() {
    if (this.thumbnail_renderer) {
      this.thumbnail_renderer.dispose();
      this.thumbnail_renderer = null as any;
    }
  }

  dispose() {
    // TODO: dispose other stuff too
    this.cleanup_player();
    this.stop_engine_cycle();
    this.renderer.dispose();
    this.scene_container.removeChild(this.renderer.domElement);
  }
}
