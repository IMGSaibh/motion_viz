import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { ThreeJSEngine } from '@/threeJS/three_js_manager';

type ThreeJSEngineContext = {
  threejs_scene_ref: React.RefObject<HTMLDivElement | null>;

  selected_motion: string | null;
  set_selected_motion: (file: string | null) => void;

  frame_count: number;
  current_frame: number;
  go_to_frame: (frame_idx: number) => void;
  play_pause: () => void;
  stop: () => void;
  pause: () => void;
  reset_engine: () => void;
  load_motion_file: (file: string) => Promise<void>;
  cleanup_player: () => void;
  cleanup_loop: () => void;
  cleanup_thumbnail_render: () => void;
  print_scene_components: () => void;
  get_thumbnail_for_frame: (i: number) => Promise<string | null>;
  is_playing: boolean;
  has_smpl_mesh: boolean;
  set_mesh_wireframe: (enabled: boolean) => void;
  set_mesh_opacity: (opacity: number) => void;
  set_motion_visibility: (mesh_visible: boolean, skeleton_visible: boolean) => void;
};

const three_js_engine_context = createContext<ThreeJSEngineContext | null>(null);

/**
 * Owns the imperative Three.js engine and exposes React-safe playback state and commands.
 *
 * The mutable engine instance lives in a ref, while UI-observable snapshots are synchronized
 * into React state. Components should use this context instead of importing engine objects
 * directly. Add React-to-engine lifecycle integration here; rendering and format-specific
 * playback implementation remain in the Three.js layer.
 */
export function ThreeJSEngineProvider({ children }: { children: React.ReactNode }) {
  // The mutable engine stays outside React state; only UI-observable snapshots trigger renders.
  const threejs_scene_ref = useRef<HTMLDivElement | null>(null);
  const threejs_mngr_ref = useRef<ThreeJSEngine | null>(null);
  const [selected_motion, set_selected_motion] = useState<string | null>(null);
  const [frame_count, set_frame_count] = useState(0);
  const [current_frame, set_current_frame] = useState(0);
  const [is_playing, set_is_playing] = useState(false);
  const [has_smpl_mesh, set_has_smpl_mesh] = useState(false);

  const sync_is_playing = useCallback(() => {
    set_is_playing(threejs_mngr_ref.current?.is_playing?.() ?? false);
  }, []);

  // The provider owns the engine and therefore also owns its render loop and disposal lifecycle.
  useEffect(() => {
    if (!threejs_scene_ref.current) return;
    const three_manager = new ThreeJSEngine(threejs_scene_ref.current);
    threejs_mngr_ref.current = three_manager;
    three_manager.start_engine_cycle();

    return () => {
      threejs_mngr_ref.current?.stop_engine_cycle?.();
      threejs_mngr_ref.current?.dispose?.();
      threejs_mngr_ref.current = null;
    };
  }, []);

  const load_motion_file = useCallback(
    async (relativ_file_url: string) => {
      if (!threejs_mngr_ref.current) return; // Engine not ready

      set_has_smpl_mesh(false);
      threejs_mngr_ref.current.cleanup_player?.();
      threejs_mngr_ref.current.cleanup_loop?.();
      threejs_mngr_ref.current.cleanup_thumbnail_render?.();
      await threejs_mngr_ref.current.load_motionfile_and_player(relativ_file_url);

      set_has_smpl_mesh(threejs_mngr_ref.current.has_smpl_mesh());

      const framecount = threejs_mngr_ref.current.get_frame_count?.() ?? 0;
      set_frame_count(framecount);

      const player = threejs_mngr_ref.current.get_current_player?.();
      // Players push frame changes into React; React does not create a second animation loop.
      player?.set_on_frame_changed_callback?.((idx: number) => {
        set_current_frame(idx);
      });
      sync_is_playing();
    },
    [sync_is_playing],
  );

  const set_mesh_opacity = useCallback((opacity: number): void => {
    threejs_mngr_ref.current?.set_mesh_opacity(opacity);
  }, []);

  const set_mesh_wireframe = useCallback((enabled: boolean): void => {
    threejs_mngr_ref.current?.set_mesh_wireframe(enabled);
  }, []);

  const set_motion_visibility = useCallback((mesh_visible: boolean, skeleton_visible: boolean): void => {
    threejs_mngr_ref.current?.set_motion_visibility(mesh_visible, skeleton_visible);
  }, []);

  const get_thumbnail_for_frame = useCallback(
    (idx: number) => threejs_mngr_ref.current?.get_thumbnail_for_frame?.(idx) ?? Promise.resolve(null),
    [],
  );

  const play_pause = useCallback(() => {
    threejs_mngr_ref.current?.play_pause?.();
    sync_is_playing();
  }, [sync_is_playing]);

  const go_to_frame = useCallback(
    (idx: number) => {
      threejs_mngr_ref.current?.go_to_frame?.(idx);
      set_current_frame(idx);
    },
    [set_current_frame],
  );

  const stop = useCallback(() => {
    threejs_mngr_ref.current?.pause?.();
    threejs_mngr_ref.current?.go_to_frame?.(0);
    set_current_frame(0);
    sync_is_playing();
  }, [sync_is_playing]);
  const pause = useCallback(() => {
    threejs_mngr_ref.current?.pause?.();
    sync_is_playing();
  }, [sync_is_playing]);

  const cleanup_player = useCallback(() => {
    set_has_smpl_mesh(false);
    threejs_mngr_ref.current?.cleanup_player?.();
  }, []);
  const cleanup_loop = useCallback(() => threejs_mngr_ref.current?.cleanup_loop?.(), []);
  const cleanup_thumbnail_render = useCallback(() => threejs_mngr_ref.current?.cleanup_thumbnail_render?.(), []);
  const print_scene_components = useCallback(() => threejs_mngr_ref.current?.print_scene_components?.(), []);
  const reset_engine = useCallback(() => {
    set_has_smpl_mesh(false);
    (set_frame_count(0), stop());
    threejs_mngr_ref.current?.cleanup_player?.();
    threejs_mngr_ref.current?.cleanup_loop?.();
    threejs_mngr_ref.current?.cleanup_thumbnail_render?.();
    go_to_frame(0);
  }, []);

  const value = useMemo<ThreeJSEngineContext>(
    () => ({
      set_mesh_opacity,
      set_mesh_wireframe,
      set_motion_visibility,
      threejs_scene_ref,

      selected_motion,
      set_selected_motion,

      frame_count,
      current_frame,

      load_motion_file,
      go_to_frame,
      play_pause,
      stop,
      pause,
      reset_engine,
      cleanup_player,
      cleanup_loop,
      cleanup_thumbnail_render,
      print_scene_components,
      get_thumbnail_for_frame,
      is_playing,
      has_smpl_mesh,
    }),
    [
      set_mesh_opacity,
      set_mesh_wireframe,
      set_motion_visibility,
      selected_motion,
      frame_count,
      current_frame,
      load_motion_file,
      go_to_frame,
      play_pause,
      stop,
      pause,
      reset_engine,
      cleanup_player,
      cleanup_loop,
      cleanup_thumbnail_render,
      print_scene_components,
      get_thumbnail_for_frame,
      is_playing,
      has_smpl_mesh,
    ],
  );

  return <three_js_engine_context.Provider value={value}>{children}</three_js_engine_context.Provider>;
}

export const use_three_js_engine_ctx = () => {
  const ctx = useContext(three_js_engine_context);
  if (!ctx) throw new Error('use_three_js_engine_ctx must be used within a ThreeJSEngineProvider');
  return ctx;
};
