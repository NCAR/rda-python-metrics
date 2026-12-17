# test_view_capture.py: PgView.run_view(), the view tools without the command line (fake DB)

import pytest

from rda_python_metrics.pg_view import ViewError
from rda_python_metrics.viewallusage import ViewALLUsage


def make_view(rows_by_year=None):
   """A ViewALLUsage whose database answers from rows_by_year {year: records dict}."""
   v = ViewALLUsage()
   v.queries = []
   v.view_dbinfo = lambda *a, **k: None
   v.pgdisconnect = lambda *a, **k: None

   def pgmget(tables, fields, cond, logact=0):
      v.queries.append((tables, fields, cond))
      for year, recs in (rows_by_year or {}).items():
         if 'allusage_{}'.format(year) in tables:
            return {k: list(vals) for k, vals in recs.items()}
      return None
   v.pgmget = pgmget
   return v


def test_run_view_returns_the_table():
   v = make_view({2025: {'Y': ['2025', '2025'], 'B': [1.5, 2.25]}})
   res = v.run_view(['-C', 'XYB', '-y', '2025', '-o', 'ALL'])
   assert res['columns'] == ['X', 'Y', 'B']
   assert res['titles'] == ['INDEX', 'YEAR', 'MBYTEREAD']
   assert res['right'] == [True, False, True] and res['precision'] == [0, 0, 3]
   assert res['rows'] == [[1, '2025', 3.75]]                 # compacted by group Y
   assert res['totals'] == ['TOTAL', None, 3.75]
   tables, fields, cond = v.queries[0]
   assert tables == 'allusage_2025' and "date BETWEEN '2025-01-01' AND '2025-12-31'" in cond


def test_run_view_without_totals_and_limit():
   v = make_view({2025: {'T': ['d627000', 'd084001', 'd633000'], 'H': [5, 3, 9]}})
   res = v.run_view(['-C', 'TH', '-y', '2025', '-o', 'ALL', '-O', 'h', '-w', '-A', '2'])     # lowercase: descending
   assert res['totals'] is None and res['rows'] == [['d633000', 9], ['d627000', 5]]


@pytest.mark.parametrize('argv, message', [
   (['-C', 'TH', '-y', '2025', '-Z', 'x'], 'Unknown Option'),
   (['-C', 'TH', '-y', '2025'], 'No Usage Found'),
   (['-C', '1H', '-y', '2025'], 'must be in short field names'),
   ([], 'no options'),
])
def test_run_view_raises_instead_of_exiting(argv, message):
   with pytest.raises(ViewError, match=message):
      make_view().run_view(argv)


def test_command_line_still_prints(capsys, monkeypatch):
   v = make_view({2025: {'Y': ['2025'], 'H': [7]}})
   monkeypatch.setattr('sys.argv', ['viewallusage', '-C', 'YH', '-y', '2025', '-o', 'ALL'])
   v.read_parameters()
   v.start_actions()
   out = capsys.readouterr().out
   assert 'YEAR' in out and '#READ' in out and '7' in out and v.RESULT is None


def test_limit_zero_means_all_rows_as_on_the_command_line():
   v = make_view({2025: {'T': ['d627000', 'd084001', 'd633000'], 'H': [5, 3, 9]}})
   res = v.run_view(['-C', 'TH', '-y', '2025', '-o', 'ALL', '-O', 'h', '-w', '-A', '0'])
   assert len(res['rows']) == 3


def test_capture_ends_with_run_view():
   v = make_view({2025: {'Y': ['2025'], 'H': [7]}})
   v.run_view(['-C', 'YH', '-y', '2025', '-o', 'ALL'])
   assert v.CAPTURE is False
   with pytest.raises(ViewError):
      v.run_view(['-C', 'TH', '-y', '2026'])
   assert v.CAPTURE is False


def test_distinct_counts_are_done_in_the_database():
   """With a distinct-count field (C = #UNIQUSER) the database groups and counts; one query
   over all the years, with the totals row from GROUPING SETS."""
   from decimal import Decimal
   v = ViewALLUsage()
   v.queries = []
   v.view_dbinfo = v.pgdisconnect = lambda *a, **k: None

   def pgmget(tables, fields, cond, logact=0):
      v.queries.append((tables, fields, cond))
      return {'T': ['d627000', None, 'd084001'], 'B': [Decimal('2.5000'), Decimal('3.7500'), Decimal('1.2500')],
              'C': [4, 5, 1], '_GT': [0, 1, 0]}
   v.pgmget = pgmget
   res = v.run_view(['-C', 'TBC', '-y', '2024', '2025', '-o', 'ALL'])
   assert len(v.queries) == 1
   tables, fields, cond = v.queries[0]
   assert tables.startswith('((SELECT ') and ' UNION ALL (SELECT ' in tables and tables.endswith(') q')
   assert 'allusage_2024' in tables and 'allusage_2025' in tables
   assert 'GROUP BY T, C' in tables          # the per-year queries still group by C
   assert fields == ('T, sum(B) B, count(DISTINCT C) + max(CASE WHEN C IS NULL THEN 1 ELSE 0 END) C, '
                     'GROUPING(T) _gt')
   assert cond == 'GROUP BY GROUPING SETS ((T), ())'
   assert res['rows'] == [['d084001', Decimal('1.2500'), 1], ['d627000', Decimal('2.5000'), 4]]   # ordered by T
   assert res['totals'] == [None, Decimal('3.7500'), 5]


def test_distinct_counts_without_totals_or_groups():
   from decimal import Decimal
   v = ViewALLUsage()
   v.queries = []
   v.view_dbinfo = v.pgdisconnect = lambda *a, **k: None
   answers = [{'T': ['d627000'], 'C': [3]}, {'H': [Decimal('12')], 'C': [7]}]
   v.pgmget = lambda tables, fields, cond, logact=0: v.queries.append((fields, cond)) or answers.pop(0)
   res = v.run_view(['-C', 'TC', '-y', '2025', '-o', 'ALL', '-w'])
   assert v.queries[0] == ('T, count(DISTINCT C) + max(CASE WHEN C IS NULL THEN 1 ELSE 0 END) C', 'GROUP BY T')
   assert res['rows'] == [['d627000', 3]] and res['totals'] is None
   v = ViewALLUsage()
   v.queries = []
   v.view_dbinfo = v.pgdisconnect = lambda *a, **k: None
   v.pgmget = lambda tables, fields, cond, logact=0: v.queries.append((fields, cond)) or answers.pop(0)
   res = v.run_view(['-C', 'HC', '-y', '2025', '-o', 'ALL'])
   assert v.queries[0][1] == 'HAVING count(*) > 0'
   assert res['rows'] == [[12, 7]] and type(res['rows'][0][0]) is int     # sum() of integers stays an integer
   assert res['totals'] == [12, 7]


def test_distinct_counts_no_usage():
   v = ViewALLUsage()
   v.view_dbinfo = v.pgdisconnect = lambda *a, **k: None
   v.pgmget = lambda *a, **k: {'T': [None], 'C': [0], '_GT': [1]}    # only the (empty) totals row
   with pytest.raises(ViewError, match='No Usage Found'):
      v.run_view(['-C', 'TC', '-y', '2025', '-o', 'ALL'])
   v.pgmget = lambda *a, **k: {}
   with pytest.raises(ViewError, match='No Usage Found'):
      v.run_view(['-C', 'C', '-y', '2025', '-o', 'ALL'])
