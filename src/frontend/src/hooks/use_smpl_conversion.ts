import { useMutation, useQuery, useQueryClient, type UseMutationResult, type UseQueryResult } from '@tanstack/react-query';
import { get_smpl_conversion_status, start_smpl_conversion } from '@/api/api_smpl_conversion';
import type { SmplConversionOptions, SmplConversionStatus } from '@/domain/smpl_conversion';

const QUERY_KEY = ['smpl_conversion'] as const;

interface SmplConversionWorkflow {
  start: UseMutationResult<SmplConversionStatus, Error, SmplConversionOptions>;
  status: UseQueryResult<SmplConversionStatus, Error>;
}

export function useSmplConversion(): SmplConversionWorkflow {
  const client = useQueryClient();
  const status = useQuery({
    queryKey: QUERY_KEY,
    queryFn: ({ signal }) => get_smpl_conversion_status(signal),
    refetchInterval: (query) => query.state.data?.status === 'running' ? 1500 : false,
    retry: false,
  });
  const start = useMutation({
    mutationFn: start_smpl_conversion,
    onSuccess: (result) => client.setQueryData(QUERY_KEY, result),
  });
  return { start, status };
}
