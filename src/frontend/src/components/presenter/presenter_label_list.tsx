import { WidgetLabelList } from '@/components/widgets/widget_label_list';
import { Box, Button, Grid } from '@mui/material';
import SaveIcon from '@mui/icons-material/Save';
import DeleteIcon from '@mui/icons-material/Delete';
import type { ErgoLabel } from '@/domain/datatypes';

type Props = {
  lable_list: ErgoLabel[];
  delete_label_from_list_on_click?: (id: string) => void;
  delete_label_list_on_click?: () => void;
  remove_generated_labels_on_click?: () => void;
  save_label_list_on_click?: () => void;
};

/**
 * Composes the label-list section from MUI controls and the reusable label-list widget.
 *
 * This presenter owns only local display state, such as whether the list is expanded, and
 * delegates persistence and label mutations through props. Add layout and presentation
 * changes here; API calls, notifications, and shared label state belong in the container,
 * hooks, or label context.
 */
export function PresenterLabelList(props: Props) {
  return (
    <Box
      sx={(theme) => ({
        bgcolor: theme.palette.wip_color_theme[500],
      })}
    >
      <Grid container spacing={0} alignItems="center" wrap="nowrap">
        <Grid size={{ xs: 12 }} sx={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap' }}>
          <Button onClick={props.delete_label_list_on_click} sx={{ flex: '1 1 140px', minWidth: 0 }}>
            <DeleteIcon fontSize="small" sx={{ mr: '0.5rem' }} />
            Clear Label-List
          </Button>
          <Button
            onClick={props.remove_generated_labels_on_click}
            disabled={!props.lable_list.some((label) => label.generated === true)}
            sx={{ flex: '1 1 140px', minWidth: 0 }}
          >
            <DeleteIcon fontSize="small" sx={{ mr: '0.5rem' }} />
            Remove Generated Labels
          </Button>
          <Button onClick={() => props.save_label_list_on_click?.()} sx={{ flex: '1 1 140px', minWidth: 0 }}>
            <SaveIcon fontSize="small" sx={{ mr: '0.5rem' }} />
            Save Label-List
          </Button>
        </Grid>
      </Grid>
      <WidgetLabelList
        labels={props.lable_list}
        delete_label_from_list_on_click={props.delete_label_from_list_on_click}
        toggle_list={true}
      />
    </Box>
  );
}
