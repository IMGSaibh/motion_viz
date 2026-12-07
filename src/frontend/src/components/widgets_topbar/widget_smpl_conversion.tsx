import { useState } from 'react';
import {
  Button, Dialog, DialogActions, DialogContent, DialogTitle, LinearProgress,
  List, ListItem, ListItemText, MenuItem, Stack, TextField, Typography,
} from '@mui/material';
import type {
  SmplConversionOptions, SmplConversionStatus, SmplFilePhase, SmplHandedness,
} from '@/domain/smpl_conversion';

export interface WidgetSmplConversionProps {
  status: SmplConversionStatus | undefined;
  is_loading: boolean;
  is_starting: boolean;
  error: string | null;
  on_start: (options: SmplConversionOptions) => void;
  on_retry: () => void;
}

const PHASE_LABELS: Record<SmplFilePhase, string> = {
  queued: 'Waiting', preparing: 'Checking skeleton and coordinates', fitting: 'Fitting body poses',
  baking: 'Exporting mesh', completed: 'Ready', skipped: 'Already available', failed: 'Failed',
};

/** Displays job state; all server communication and polling belong to the hook/container. */
export function WidgetSmplConversion(props: WidgetSmplConversionProps) {
  const [open, set_open] = useState(false);
  const [fps, set_fps] = useState('60');
  const [scale, set_scale] = useState('auto');
  const [handedness, set_handedness] = useState<SmplHandedness>('auto');
  const running = props.status?.status === 'running';
  const files = props.status?.files ?? [];
  const finished = files.filter((file) => ['completed', 'skipped', 'failed'].includes(file.phase)).length;
  const active = files.find((file) => file.phase === 'fitting' || file.phase === 'baking');
  const fraction = active && active.frame_count > 0 ? Math.min(1, active.frames_done / active.frame_count) : 0;
  const activeProgress = active ? (active.phase === 'fitting' ? fraction * 0.85 : 0.85 + fraction * 0.15) : 0;
  const progress = files.length > 0 ? 100 * (finished + activeProgress) / files.length : 0;
  const validFps = Number.isFinite(Number(fps)) && Number(fps) > 0 && Number(fps) <= 1000;

  function start(): void {
    props.on_start({ fps: Number(fps), scale: scale === 'auto' ? 'auto' : Number(scale), handedness });
  }

  function open_dialog(): void {
    set_open(true);
    props.on_retry();
  }

  return (
    <>
      <Button onClick={open_dialog}>
        {running ? `SMPL-X: ${finished}/${files.length}` : 'Convert NPY to SMPL-X'}
      </Button>
      <Dialog open={open} onClose={() => set_open(false)} fullWidth maxWidth="sm">
        <DialogTitle>Convert all NPY files to SMPL-X</DialogTitle>
        <DialogContent dividers>
          <Stack spacing={2}>
            <Typography variant="body2">
              Fits a body mesh to every NPY motion. Existing meshes are skipped. Source files are preserved.
            </Typography>
            <Stack direction="row" spacing={2}>
              <TextField
                label="FPS" type="number" size="small" value={fps} disabled={running || props.is_starting}
                error={!validFps} inputProps={{ min: 1, max: 1000, step: 1 }}
                onChange={(event) => set_fps(event.target.value)}
              />
              <TextField
                label="Position units" select size="small" fullWidth value={scale}
                disabled={running || props.is_starting} onChange={(event) => set_scale(event.target.value)}
              >
                <MenuItem value="auto">Auto (body dimensions)</MenuItem>
                <MenuItem value="1">Meters</MenuItem>
                <MenuItem value="0.1">Decimeters</MenuItem>
                <MenuItem value="0.01">Centimeters</MenuItem>
                <MenuItem value="0.001">Millimeters</MenuItem>
              </TextField>
            </Stack>
            <TextField
              label="Coordinate system" select size="small" value={handedness}
              disabled={running || props.is_starting}
              onChange={(event) => set_handedness(event.target.value as SmplHandedness)}
            >
              <MenuItem value="auto">Auto (skeleton and feet)</MenuItem>
              <MenuItem value="right">Right-handed</MenuItem>
              <MenuItem value="left">Left-handed (reflected axes)</MenuItem>
            </TextField>
            <Typography variant="body2" color="text.secondary">
              FPS applies to new exports. Auto units estimate adult body dimensions; choose known units when available.
            </Typography>
            {props.is_loading && <LinearProgress aria-label="Loading conversion status" />}
            {props.error && (
              <Stack spacing={1}>
                <Typography color="error" role="alert">{props.error}</Typography>
                <Button onClick={props.on_retry}>Refresh status</Button>
              </Stack>
            )}
            {running && (
              <>
                <LinearProgress variant="determinate" value={progress} aria-label="SMPL-X conversion progress" />
                <Typography variant="body2" role="status">
                  {finished}/{files.length} files finished. Conversion continues when this window is closed.
                </Typography>
              </>
            )}
            {props.status?.message && <Typography variant="body2" role="status">{props.status.message}</Typography>}
            {files.length > 0 && (
              <List dense sx={{ maxHeight: 280, overflow: 'auto' }}>
                {files.map((file) => (
                  <ListItem key={file.name}>
                    <ListItemText
                      primary={`${file.name}: ${PHASE_LABELS[file.phase]}`}
                      primaryTypographyProps={{ color: file.phase === 'failed' ? 'error' : 'text.primary' }}
                      secondary={[
                        file.frame_count > 0 && `${file.frames_done}/${file.frame_count} frames`, file.detail,
                      ].filter(Boolean).join(' · ')}
                    />
                  </ListItem>
                ))}
              </List>
            )}
            {props.status?.status === 'completed' && files.length > 0 && (
              <Typography variant="body2">Select an existing NPY file again to load its mesh.</Typography>
            )}
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => set_open(false)}>Close</Button>
          <Button
            onClick={start} disabled={running || props.is_starting || props.is_loading || !validFps}
            variant="contained"
          >
            {props.is_starting ? 'Starting…' : 'Start conversion'}
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}
