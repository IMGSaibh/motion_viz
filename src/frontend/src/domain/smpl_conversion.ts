export type SmplHandedness = 'auto' | 'right' | 'left';

export interface SmplConversionOptions {
  fps: number;
  scale: 'auto' | number;
  handedness: SmplHandedness;
}

export type SmplFilePhase = 'queued' | 'preparing' | 'fitting' | 'baking' | 'completed' | 'skipped' | 'failed';

export interface SmplConversionFile {
  name: string;
  phase: SmplFilePhase;
  frame_count: number;
  frames_done: number;
  detail: string;
}

export interface SmplConversionStatus {
  job_id: string | null;
  status: 'idle' | 'running' | 'completed' | 'failed';
  message: string;
  files: SmplConversionFile[];
}
