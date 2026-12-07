import { WidgetFileOperations } from '@/components/widgets_topbar/widget_file_operations';
import { WidgetMotionDescriptorBar } from '@/components/widgets_topbar/widget_motion_descriptor';
import { WidgetConvertMotionFile } from '@/components/widgets_topbar/widget_motion_file_conversion';
import { WidgetMotionTraining } from '@/components/widgets_topbar/widget_motion_training';
import { WidgetListFiles } from '@/components/widgets_topbar/widget_list_motion_files';
import { AppBar, Toolbar, Stack, Box, Container } from '@mui/material';
import { WidgetHotkeyProfile } from '@/components/widgets_topbar/widget_hotkey_profile';
import { WidgetSmplConversion, type WidgetSmplConversionProps } from '@/components/widgets_topbar/widget_smpl_conversion';

type Props = {
  smpl_conversion: WidgetSmplConversionProps;
  file_dialog_reference: React.RefObject<HTMLInputElement | null>;
  file_dialog_on_change: (e: React.ChangeEvent<HTMLInputElement>) => void;
  file_upload_is_pending: boolean;

  motion_config_reference: { [key: string]: React.RefObject<HTMLInputElement | null> };
  motion_config_is_open: boolean;
  motion_config_on_click: () => void;
  motion_config_create_on_click: () => void;
  motion_config_is_pending: boolean;

  convert_motionstack_files_on_click: (e: React.MouseEvent<HTMLButtonElement>) => void;
  motionstack_conversion_is_pending: boolean;
  descriptor_type_selected: string | null;
  descriptor_type_on_select: (descriptor_type: string) => void;
  descriptor_type_list_on_open: () => void;

  files_for_training: Array<{ type: string; name: string }>;
  motion_file_selected: string | null;
  motion_file_list_on_select: (filename: string) => void;
  files_for_training_on_open: () => void;

  is_training_pending: boolean;
  start_training_with_selected_files: (selectedFiles: string[]) => void;
};

/**
 * Composes the application top bar from file, conversion, descriptor, and selection widgets.
 *
 * All data and event handlers enter through props, keeping this component independent of
 * API hooks and global state. Add top-bar layout and widget composition here; file workflow,
 * request handling, and cross-feature resets belong in `ContainerTopbar`.
 */
export function PresenterTopbar(props: Props) {
  return (
    <>
      {/* Menu: Topbar */}
      <AppBar position="static">
        <Toolbar>
          <Container maxWidth={false} disableGutters>
            <Stack direction="row" alignItems="center" flexWrap="nowrap" spacing={2} sx={{ minWidth: 0 }}>
              {/* LEFT: Buttons */}
              <Stack direction="row" spacing={2} alignItems="center" flexWrap="nowrap" sx={{ minWidth: 0, flex: 1, overflowX: 'auto' }}>
                <Box
                  sx={{
                    display: 'flex',
                    flexWrap: 'nowrap',
                    alignItems: 'center',
                    gap: 1,
                    '& > *': { flexShrink: 0 },
                    '& > .MuiButton-root': { whiteSpace: 'nowrap' },
                  }}
                >
                  <WidgetHotkeyProfile />
                  <WidgetFileOperations
                    {...{
                      file_dialog_reference: props.file_dialog_reference,
                      file_dialog_on_change: props.file_dialog_on_change,
                      file_upload_is_pending: props.file_upload_is_pending,
                    }}
                  />
                  <WidgetConvertMotionFile
                    {...{
                      convert_motionstack_files_on_click: props.convert_motionstack_files_on_click,
                      motionstack_conversion_is_pending: props.motionstack_conversion_is_pending,
                      descriptor_type_selected: props.descriptor_type_selected,
                      descriptor_type_on_select: props.descriptor_type_on_select,
                      descriptor_type_list_on_open: props.descriptor_type_list_on_open,
                    }}
                  />
                  <WidgetSmplConversion {...props.smpl_conversion} />
                  <WidgetMotionTraining
                    {...{
                      files_for_training: props.files_for_training
                        .filter((file) => file.type === 'npy')
                        .map((file) => file.name),
                      is_training_pending: props.is_training_pending,
                      files_for_training_on_open: props.files_for_training_on_open,
                      start_training_with_selected_files: props.start_training_with_selected_files,
                    }}
                  />
                  <WidgetMotionDescriptorBar
                    {...{
                      motion_config_reference: props.motion_config_reference,
                      motion_config_is_open: props.motion_config_is_open,
                      motion_config_on_click: props.motion_config_on_click,
                      motion_config_create_on_click: props.motion_config_create_on_click,
                      motion_config_is_pending: props.motion_config_is_pending,
                    }}
                  />
                </Box>
              </Stack>
              {/* RIGHT: Select – fixed min width */}
              <Box sx={{ width: { xs: '40%', md: '25%' }, maxWidth: 320, minWidth: 0, flexShrink: 0 }}>
                <WidgetListFiles
                  motion_files={props.files_for_training}
                  motion_file_selected={props.motion_file_selected}
                  motion_file_list_on_select={props.motion_file_list_on_select}
                  motion_file_list_on_open={props.files_for_training_on_open}
                />
              </Box>
            </Stack>
          </Container>
        </Toolbar>
      </AppBar>
    </>
  );
}
