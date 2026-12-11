import { useState } from 'react';
import { Box } from '@mui/material';
import { use_three_js_engine_ctx } from '@/context/context_three_js_engine';
import { PresenterMotionVisibilityControls } from '@/components/presenter/presenter_motion_visibility_control';

export function ContainerMotionVisibilityControls() {
  const { set_motion_visibility, set_mesh_wireframe, set_mesh_opacity, has_smpl_mesh } = use_three_js_engine_ctx();

  const [mesh_opacity, set_mesh_opacity_value] = useState(1);

  function change_mesh_opacity(opacity: number): void {
    set_mesh_opacity_value(opacity);
    set_mesh_opacity(opacity);
  }

  const [mesh_visible, set_mesh_visible] = useState(true);
  const [skeleton_visible, set_skeleton_visible] = useState(true);

  const [wireframe, set_wireframe] = useState(false);

  function toggle_wireframe(): void {
    const enabled = !wireframe;
    set_wireframe(enabled);
    set_mesh_wireframe(enabled);
  }

  function toggle_mesh(): void {
    const visible = !mesh_visible;
    set_mesh_visible(visible);
    set_motion_visibility(visible, skeleton_visible);
  }

  function toggle_skeleton(): void {
    const visible = !skeleton_visible;
    set_skeleton_visible(visible);
    set_motion_visibility(mesh_visible, visible);
  }

  if (!has_smpl_mesh) return null;

  return (
    <Box
      sx={{
        px: 2,
        py: 2,
        bgcolor: 'background.paper',
        color: 'text.primary',
        borderRadius: 1,
      }}
    >
      <PresenterMotionVisibilityControls
        wireframe={wireframe}
        on_toggle_wireframe={toggle_wireframe}
        mesh_visible={mesh_visible}
        mesh_opacity={mesh_opacity}
        on_mesh_opacity_change={change_mesh_opacity}
        skeleton_visible={skeleton_visible}
        on_toggle_mesh={toggle_mesh}
        on_toggle_skeleton={toggle_skeleton}
      />
    </Box>
  );
}
