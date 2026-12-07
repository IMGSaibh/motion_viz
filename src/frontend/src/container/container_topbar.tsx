import { useRef, useState } from 'react';
import type { MotionDescriptorData } from '@/api/api_motion_files';
import { PresenterTopbar } from '@/components/presenter/presenter_topbar';
import { use_ergo_methods_cxt } from '@/context/contex_ergo_methods';
import { use_frame_slider_context } from '@/context/context_frame_slider';
import { use_clear_label_list_ctx, use_load_slider_labels_for_file_ctx } from '@/context/context_slider_label_list';
import { use_snackbar_ctx } from '@/context/context_snackbar';
import { use_three_js_engine_ctx } from '@/context/context_three_js_engine';
import { useFileUpload } from '@/hooks/use_file_upload';
import { useMotionDescriptor } from '@/hooks/use_motion_descriptor';
import { useMotionFiles } from '@/hooks/use_motion_files';
import { useMotionstackConversion } from '@/hooks/use_motionstack_conversion';
import { useLoadLabels } from '@/hooks/use_load_labels';
import { create_empty_rula_selection } from '@/domain/label_logic';
import { useStartTraining } from '@/hooks/use_start_training';
import { useSmplConversion } from '@/hooks/use_smpl_conversion';
import type { SmplConversionOptions } from '@/domain/smpl_conversion';

function get_error_message(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

/**
 * Coordinates the top-bar workflows across API hooks, shared state, and the Three.js engine.
 *
 * File upload, descriptor creation, conversion, motion selection, related state resets, and
 * user feedback are orchestrated here. The component passes render-ready data and callbacks
 * to `PresenterTopbar`; transport details stay in hooks and top-bar layout stays in the
 * presenter/widgets.
 */
export function ContainerTopbar() {
  const { selected_motion, set_selected_motion, load_motion_file, go_to_frame, stop } = use_three_js_engine_ctx();
  const { set_range } = use_frame_slider_context();
  const { success, warning, error } = use_snackbar_ctx();
  const { set_rula_selected, set_owas_selected } = use_ergo_methods_cxt();

  const file_dialog_reference = useRef<HTMLInputElement>(null);
  const [motion_config_is_open, set_motion_config_is_open] = useState(false);
  const [descriptor_type_selected, set_descriptor_type_selected] = useState<string | null>(null);

  const motion_config_references = {
    format: useRef<HTMLInputElement>(null),
    abbrev: useRef<HTMLInputElement>(null),
    scale: useRef<HTMLInputElement>(null),
    positions: useRef<HTMLInputElement>(null),
    rotations: useRef<HTMLInputElement>(null),
    systemname: useRef<HTMLInputElement>(null),
    fps: useRef<HTMLInputElement>(null),
    jointcount: useRef<HTMLInputElement>(null),
    coloffset: useRef<HTMLInputElement>(null),
    colgap: useRef<HTMLInputElement>(null),
    dimsize: useRef<HTMLInputElement>(null),
  } as const;

  const motion_files = useMotionFiles();
  const file_upload = useFileUpload();
  const motion_descriptor = useMotionDescriptor();
  const motionstack_conversion = useMotionstackConversion();
  const load_labels = useLoadLabels();
  const start_training = useStartTraining();
  const smpl_conversion = useSmplConversion();

  const { frame_slider_value, set_frame_slider_value } = use_frame_slider_context();
  const clear_slider_label_list = use_clear_label_list_ctx();
  const load_slider_labels_for_file = use_load_slider_labels_for_file_ctx();

  async function handle_file_dialog_on_change(event: React.ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files || []);
    if (files.length === 0) return;
    try {
      const result = await file_upload.mutateAsync(files);
      if (result.unsupported_files.length > 0) {
        error(`unsupported files: ${result.unsupported_files.join(', ')}`);
      } else if (result.skipped_existing_files.length > 0) {
        warning(`Upload successful; Files skipped: ${result.skipped_existing_files.join(', ')}`);
      } else if (result.saved_count > 0) {
        success(`Upload successful: ${result.saved_count} file(s) saved`);
      } else {
        warning(result.warning || 'No files uploaded.');
      }
    } catch (requestError: unknown) {
      error(get_error_message(requestError, 'Upload failed'));
    } finally {
      event.target.value = '';
    }
  }

  function handle_motion_config_on_click() {
    set_motion_config_is_open((previous) => !previous);
  }

  async function handle_motion_config_create_on_click() {
    const data: MotionDescriptorData = {
      format: motion_config_references.format.current?.value || 'csv',
      abbrev: motion_config_references.abbrev.current?.value || '',
      scale: parseFloat(motion_config_references.scale.current?.value || '1'),
      positions: motion_config_references.positions.current?.value || 'absolute',
      rotations: motion_config_references.rotations.current?.value || 'none',
      systemname: motion_config_references.systemname.current?.value || '',
      fps: parseInt(motion_config_references.fps.current?.value || '30'),
      jointcount: parseInt(motion_config_references.jointcount.current?.value || '30'),
      coloffset: parseInt(motion_config_references.coloffset.current?.value || '0'),
      colgap: parseInt(motion_config_references.colgap.current?.value || '0'),
      dimsize: parseInt(motion_config_references.dimsize.current?.value || '3'),
    };

    try {
      const result = await motion_descriptor.mutateAsync(data);
      if (result.warning) error(`Motion Descriptor: ${result.warning}`);
      else success(result.message || 'Config file created');
    } catch (requestError: unknown) {
      error(get_error_message(requestError, 'Descriptor creation failed'));
    }
  }

  function reset_current_motion() {
    set_selected_motion(null);
    stop();
    go_to_frame(0);
    set_frame_slider_value(0);
    set_range(null);
    clear_slider_label_list();
  }

  async function handle_motion_file_list_on_open() {
    const result = await motion_files.refetch();
    if (result.error) error(get_error_message(result.error, 'Could not refresh file list'));
  }

  async function handle_motion_file_list_on_select(relativ_file_url: string) {
    reset_current_motion();
    if (!relativ_file_url) return;

    set_selected_motion(relativ_file_url);
    try {
      await load_motion_file(relativ_file_url);
      stop();
      go_to_frame(0);
      set_frame_slider_value(0);
      set_range(null);
      const loaded_labels = await load_labels.mutateAsync(relativ_file_url);
      load_slider_labels_for_file(loaded_labels);
      set_rula_selected(create_empty_rula_selection());
      set_owas_selected({ CAT_BACK: null, CAT_ARMS: null, CAT_LEGS: null });

      if (loaded_labels.length > 0) success(`Loaded ${loaded_labels.length} label(s) for ${relativ_file_url}`);
    } catch (requestError: unknown) {
      clear_slider_label_list();
      error(get_error_message(requestError, `Could not load ${relativ_file_url}`));
    }
  }

  async function handle_convert_with_motionstack() {
    if (!descriptor_type_selected) {
      warning('Please select a descriptor type.');
      return;
    }

    try {
      const response = await motionstack_conversion.mutateAsync(descriptor_type_selected);
      if (response.warning) warning(response.warning);
      else success(response.message || 'Conversion with motionstack completed.');
    } catch (requestError: unknown) {
      error(get_error_message(requestError, 'Conversion failed'));
    }
  }

  async function handle_start_training_with_selected_files(selectedFiles: string[]) {
    try {
      const response = await start_training.mutateAsync(selectedFiles);
      if (response.warning) warning(response.warning);
      else success(`${response.message}`);
    } catch (requestError: unknown) {
      error(get_error_message(requestError, 'Could not start training'));
    }
  }

  async function handle_start_smpl_conversion(options: SmplConversionOptions): Promise<void> {
    try {
      await smpl_conversion.start.mutateAsync(options);
    } catch (requestError: unknown) {
      error(get_error_message(requestError, 'Could not start SMPL-X conversion'));
    }
  }

  function handle_descriptor_type_selected(descriptor_type: string) {
    set_descriptor_type_selected(descriptor_type || null);
  }
  function handle_descriptor_type_list_on_open() {
    // set_descriptor_type_list_open(true);
  }

  return (
    <PresenterTopbar
      smpl_conversion={{
        status: smpl_conversion.status.data,
        is_loading: smpl_conversion.status.isPending,
        is_starting: smpl_conversion.start.isPending,
        error: smpl_conversion.start.error?.message ?? smpl_conversion.status.error?.message ?? null,
        on_start: handle_start_smpl_conversion,
        on_retry: () => {
          void smpl_conversion.status.refetch();
        },
      }}
      file_dialog_reference={file_dialog_reference}
      file_dialog_on_change={handle_file_dialog_on_change}
      file_upload_is_pending={file_upload.isPending}
      convert_motionstack_files_on_click={handle_convert_with_motionstack}
      motionstack_conversion_is_pending={motionstack_conversion.isPending}
      descriptor_type_selected={descriptor_type_selected}
      descriptor_type_on_select={handle_descriptor_type_selected}
      descriptor_type_list_on_open={handle_descriptor_type_list_on_open}
      motion_config_reference={motion_config_references}
      motion_config_is_open={motion_config_is_open}
      motion_config_on_click={handle_motion_config_on_click}
      motion_config_create_on_click={handle_motion_config_create_on_click}
      motion_config_is_pending={motion_descriptor.isPending}
      files_for_training_on_open={handle_motion_file_list_on_open}
      files_for_training={motion_files.data ?? []}
      is_training_pending={start_training.isPending}
      start_training_with_selected_files={handle_start_training_with_selected_files}
      motion_file_selected={selected_motion}
      motion_file_list_on_select={handle_motion_file_list_on_select}
    />
  );
}
