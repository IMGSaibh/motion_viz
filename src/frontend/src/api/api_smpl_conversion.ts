import { api_get_base_url } from '@/utils/api_url';
import { assert_response_ok, parse_record, read_string } from '@/api/api_response';
import type { SmplConversionOptions, SmplConversionStatus, SmplFilePhase } from '@/domain/smpl_conversion';

const ENDPOINT = '/api_smpl_conversion';
const PHASES: readonly SmplFilePhase[] = ['queued', 'preparing', 'fitting', 'baking', 'completed', 'skipped', 'failed'];

function read_count(record: Record<string, unknown>, key: string): number {
  const value = record[key];
  if (typeof value !== 'number' || !Number.isSafeInteger(value) || value < 0) {
    throw new Error(`Invalid SMPL-X response field: ${key}`);
  }
  return value;
}

function parse_status(value: unknown): SmplConversionStatus {
  const record = parse_record(value, 'SMPL-X conversion');
  const status = record.status;
  if (status !== 'idle' && status !== 'running' && status !== 'completed' && status !== 'failed') {
    throw new Error('Invalid SMPL-X job status');
  }
  if (record.job_id !== null && typeof record.job_id !== 'string') throw new Error('Invalid SMPL-X job ID');
  if (!Array.isArray(record.files)) throw new Error('Invalid SMPL-X file list');
  return {
    job_id: record.job_id,
    status,
    message: read_string(record, 'message'),
    files: record.files.map((value: unknown) => {
      const file = parse_record(value, 'SMPL-X file');
      const phase = read_string(file, 'phase');
      if (!PHASES.includes(phase as SmplFilePhase)) throw new Error('Invalid SMPL-X file phase');
      return {
        name: read_string(file, 'name'),
        phase: phase as SmplFilePhase,
        frame_count: read_count(file, 'frame_count'),
        frames_done: read_count(file, 'frames_done'),
        detail: read_string(file, 'detail'),
      };
    }),
  };
}

export async function start_smpl_conversion(options: SmplConversionOptions): Promise<SmplConversionStatus> {
  const response = await fetch(api_get_base_url(`${ENDPOINT}/start_smpl_conversion`), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(options),
  });
  await assert_response_ok(response, 'Start SMPL-X conversion');
  return parse_status(await response.json());
}

export async function get_smpl_conversion_status(signal?: AbortSignal): Promise<SmplConversionStatus> {
  const response = await fetch(api_get_base_url(`${ENDPOINT}/status`), { signal, cache: 'no-store' });
  await assert_response_ok(response, 'SMPL-X conversion status');
  return parse_status(await response.json());
}
