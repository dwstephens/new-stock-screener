import { beforeEach, describe, expect, it, vi } from 'vitest';

import { groupRequestParams, triggerBackfill, triggerCalculation } from './groups';

const { post } = vi.hoisted(() => ({ post: vi.fn() }));

vi.mock('./client', () => ({
  default: { post },
}));

beforeEach(() => {
  post.mockReset();
  post.mockResolvedValue({ data: { task_id: 'group-task' } });
});

describe('groupRequestParams', () => {
  it('adds as_of_date only when an anchor is present', () => {
    expect(groupRequestParams({ market: 'HK', limit: 197 }, '2026-03-16')).toEqual({
      market: 'HK',
      limit: 197,
      as_of_date: '2026-03-16',
    });
    expect(groupRequestParams({ market: 'HK', limit: 197 }, null)).toEqual({
      market: 'HK',
      limit: 197,
    });
  });

  describe('manual group task requests', () => {
    it('sends the selected market for calculation and historical backfill', async () => {
      await triggerCalculation(null, 'AU');
      await triggerBackfill('2026-03-19', '2026-03-20', 'AU');

      expect(post).toHaveBeenNthCalledWith(
        1,
        '/v1/groups/rankings/calculate',
        { calculation_date: null, market: 'AU' },
      );
      expect(post).toHaveBeenNthCalledWith(
        2,
        '/v1/groups/rankings/backfill',
        {
          start_date: '2026-03-19',
          end_date: '2026-03-20',
          market: 'AU',
        },
      );
    });

    it('retains the US default for existing callers', async () => {
      await triggerCalculation();
      await triggerBackfill('2026-03-19', '2026-03-20');

      expect(post).toHaveBeenNthCalledWith(
        1,
        '/v1/groups/rankings/calculate',
        { calculation_date: null, market: 'US' },
      );
      expect(post).toHaveBeenNthCalledWith(
        2,
        '/v1/groups/rankings/backfill',
        {
          start_date: '2026-03-19',
          end_date: '2026-03-20',
          market: 'US',
        },
      );
    });
  });
});
