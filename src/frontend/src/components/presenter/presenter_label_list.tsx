import { WidgetLabelList } from '@/components/widgets/widget_label_list';
import { Box, Button, Collapse, Grid, Typography } from '@mui/material';
import SaveIcon from '@mui/icons-material/Save';
import DeleteIcon from '@mui/icons-material/Delete';
import BarChartIcon from '@mui/icons-material/BarChart';
import { useState } from 'react';
import type { ErgoLabel } from '@/domain/datatypes';
import { get_label_image_by_feature_id } from '@/Assets/label_images';

type HistogramBar = {
  label: string;
  code: string;
  count: number;
  prevalence: number;
  frames: number;
};

type MethodHistogram = {
  method: 'OWAS' | 'RULA';
  total: number;
  max_frames: number;
  bars: HistogramBar[];
};

const CATEGORY_LABELS: Record<string, string> = {
  CAT_BACK: 'Back',
  CAT_ARMS: 'Arms',
  CAT_LEGS: 'Legs',
  CAT_UPPERARM: 'Upper arm',
  CAT_LOWERARM: 'Lower arm',
  CAT_WRIST: 'Wrist',
  CAT_NECK: 'Neck',
  CAT_TRUNK: 'Trunk',
};

function build_method_histogram(labels: ErgoLabel[], method: MethodHistogram['method']): MethodHistogram {
  const method_labels = labels.filter((label) => label.ergo_method?.toUpperCase() === method);
  const buckets = new Map<string, { label: string; code: string; count: number; frames: number }>();

  method_labels.forEach((label) => {
    const categories = [...(label.categories ?? [])].sort((a, b) => a.id - b.id || a.name.localeCompare(b.name));
    const parts = categories.map((category) => {
      const features = [...category.features].sort((a, b) => a.id - b.id);
      const feature_ids = features.map((feature) => feature.id);
      const feature_names = features.map(
        (feature) => get_label_image_by_feature_id(method, category.name, feature.id)?.name.trim() ?? String(feature.id),
      );
      return {
        signature: `${category.name}:${feature_ids.join(',')}`,
        label: `${CATEGORY_LABELS[category.name] ?? category.name}: ${feature_names.join(', ') || 'Unspecified'}`,
      };
    });
    const signature = parts.map((part) => part.signature).join('|') || 'unspecified';
    const display_label = parts.map((part) => part.label).join(' · ') || 'Unspecified label';
    const code = categories.map((category) => {
      const feature_ids = [...category.features].map((feature) => feature.id).sort((a, b) => a - b);
      return feature_ids.join('+') || '0';
    }).join('-') || '—';
    const frame_sum = Math.abs(label.end_frame - label.start_frame) + 1;
    const existing = buckets.get(signature);
    if (existing) {
      existing.count += 1;
      existing.frames += frame_sum;
    } else {
      buckets.set(signature, { label: display_label, code, count: 1, frames: frame_sum });
    }
  });

  const bars = [...buckets.values()]
    .map((bucket) => ({ ...bucket, prevalence: bucket.count / method_labels.length }))
    .sort((a, b) => b.count - a.count || a.label.localeCompare(b.label));

  return {
    method,
    total: method_labels.length,
    max_frames: Math.max(0, ...bars.map((bar) => bar.frames)),
    bars,
  };
}

type Props = {
  lable_list: ErgoLabel[];
  is_motion_loaded: boolean;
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
  const [histogram_open, set_histogram_open] = useState(false);
  const histograms = histogram_open
    ? (['OWAS', 'RULA'] as const).map((method) => build_method_histogram(props.lable_list, method))
    : [];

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
          <Button
            onClick={() => set_histogram_open((open) => !open)}
            aria-expanded={histogram_open}
            aria-controls="label-histogram"
            startIcon={<BarChartIcon />}
            sx={{ flex: '1 1 180px', minWidth: 0 }}
          >
            {histogram_open ? 'Hide label histogram' : 'Show label histogram'}
          </Button>
        </Grid>
      </Grid>
      <Collapse in={histogram_open}>
        <Box
          id="label-histogram"
          component="section"
          aria-label="Label prevalence histogram"
          sx={(theme) => ({
            p: 1.5,
            borderBottom: `1px solid ${theme.palette.wip_color_theme[200]}`,
          })}
        >
          {histograms.every((histogram) => histogram.total === 0) ? (
            <Typography variant="body2">No OWAS or RULA labels to plot.</Typography>
          ) : (
            histograms
              .filter((histogram) => histogram.total > 0)
              .map((histogram) => (
                <Box key={histogram.method} sx={{ mb: 2, '&:last-child': { mb: 0 } }}>
                  <Typography variant="subtitle2" sx={{ mb: 1 }}>
                    {histogram.method} ({histogram.total} labels)
                  </Typography>
                  {histogram.bars.map((bar) => (
                    <Box key={bar.label} sx={{ mb: 1.5 }}>
                      <Typography variant="caption" sx={{ overflowWrap: 'anywhere', lineHeight: 1.2 }}>
                        {bar.label}
                      </Typography>
                      <Typography
                        component="code"
                        variant="body2"
                        color="text.primary"
                        sx={{ display: 'block', lineHeight: 1.2, fontWeight: 600 }}
                      >
                        Code: {bar.code}
                      </Typography>
                      {[
                        {
                          key: 'prevalence',
                          value: `${bar.count} (${new Intl.NumberFormat(undefined, { style: 'percent', maximumFractionDigits: 1 }).format(bar.prevalence)})`,
                          width: bar.prevalence * 100,
                        },
                        {
                          key: 'frames',
                          value: new Intl.NumberFormat().format(bar.frames),
                          width: histogram.max_frames > 0 ? (bar.frames / histogram.max_frames) * 100 : 0,
                        },
                      ].map((metric) => (
                        <Box
                          key={metric.key}
                          role="img"
                          aria-label={`${bar.label}, ${metric.key}: ${metric.value}`}
                          sx={{ display: 'flex', alignItems: 'center', gap: 1, mt: 0.35 }}
                        >
                          <Box
                            sx={{
                              flex: 1,
                              minWidth: 0,
                              height: 8,
                              bgcolor: 'action.hover',
                              borderRadius: 0.5,
                              overflow: 'hidden',
                            }}
                          >
                            <Box
                              sx={(theme) => ({
                                width: `${metric.width}%`,
                                height: '100%',
                                bgcolor: metric.key === 'prevalence' ? theme.palette.primary.main : theme.palette.secondary.main,
                              })}
                            />
                          </Box>
                          <Typography
                            variant="caption"
                            sx={{ width: 96, flexShrink: 0, textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}
                          >
                            {metric.value}
                          </Typography>
                        </Box>
                      ))}
                    </Box>
                  ))}
                </Box>
              ))
          )}
        </Box>
      </Collapse>
      {!props.is_motion_loaded && (
        <WidgetLabelList
          labels={props.lable_list}
          delete_label_from_list_on_click={props.delete_label_from_list_on_click}
          toggle_list={true}
        />
      )}
    </Box>
  );
}
