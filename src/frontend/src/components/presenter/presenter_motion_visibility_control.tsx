import { Checkbox, FormControlLabel, FormGroup } from '@mui/material';

type Props = {
  wireframe: boolean;
  on_toggle_wireframe: () => void;
  mesh_visible: boolean;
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
