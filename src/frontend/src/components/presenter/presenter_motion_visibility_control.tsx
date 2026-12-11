import { Box, Checkbox, FormControlLabel, FormGroup, Slider, Typography } from '@mui/material';

type Props = {
  wireframe: boolean;
  on_toggle_wireframe: () => void;
  mesh_visible: boolean;
  mesh_opacity: number;
  on_mesh_opacity_change: (opacity: number) => void;
  skeleton_visible: boolean;
  on_toggle_mesh: () => void;
  on_toggle_skeleton: () => void;
};

export function PresenterMotionVisibilityControls(props: Props) {
  return (
    <FormGroup sx={{ '& .MuiFormControlLabel-root': { ml: 0, mr: 0 } }}>
      <FormControlLabel
        control={<Checkbox checked={props.mesh_visible} onChange={props.on_toggle_mesh} />}
        label="SMPL-X mesh"
      />
      <Box sx={{ px: 1 }}>
        <Typography variant="caption">Mesh opacity: {Math.round(props.mesh_opacity * 100)}%</Typography>
        <Slider
          aria-label="Mesh opacity"
          min={0}
          max={100}
          step={1}
          value={Math.round(props.mesh_opacity * 100)}
          disabled={!props.mesh_visible}
          onChange={(_, value) => {
            if (typeof value === 'number') props.on_mesh_opacity_change(value / 100);
          }}
        />
      </Box>
      <FormControlLabel
        control={<Checkbox checked={props.skeleton_visible} onChange={props.on_toggle_skeleton} />}
        label="Skeleton"
      />
      <FormControlLabel
        control={<Checkbox checked={props.wireframe} onChange={props.on_toggle_wireframe} />}
        label="Wireframe"
      />
    </FormGroup>
  );
}
