import type { ReactNode } from 'react';
import { Box } from '@mui/material';

type Props = {
  topbar: ReactNode;
  controls: ReactNode;
  footer: ReactNode;
};

/** Places the UI over the scene while leaving empty areas available to orbit controls. */
export function PresenterAppLayout({ topbar, controls, footer }: Props) {
  return (
    <Box
      sx={{
        position: 'fixed',
        inset: 0,
        display: 'grid',
        gridTemplateRows: 'auto minmax(0, 1fr) auto',
        pointerEvents: 'none',
      }}
    >
      <Box sx={{ minWidth: 0, pointerEvents: 'auto' }}>{topbar}</Box>
      <Box sx={{ minHeight: 0, overflow: 'auto' }}>
        <Box sx={{ width: 'fit-content', pointerEvents: 'auto' }}>{controls}</Box>
      </Box>
      <Box sx={{ minHeight: 0, maxHeight: '50dvh', overflow: 'auto', pointerEvents: 'auto' }}>
        {footer}
      </Box>
    </Box>
  );
}
