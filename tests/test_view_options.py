# test_view_options.py: option bugs fixed in 3.0.22 (fake DB; queries are captured, not run)

import importlib

import pytest

from rda_python_metrics.pg_view import ViewError

TOOLS = ['viewallusage', 'viewwebusage', 'viewordusage', 'viewrqstusage', 'viewtdsusage',
         'viewosdfusage', 'viewawsusage', 'viewcodusage', 'viewcheckusage']


def make_view(module, notices=(7, 8)):
   """A view of module whose pgmget records its queries; emnotice returns notices."""
   mod = importlib.import_module('rda_python_metrics.' + module)
   cls = [c for n, c in vars(mod).items() if isinstance(c, type) and n.lower() == module][0]
   v = cls()
   v.queries = []
   v.view_dbinfo = lambda *a, **k: None
   v.pgdisconnect = lambda *a, **k: None

   def pgmget(tables, fields, cond, logact=0):
      v.queries.append((tables, cond))
      return {'emid': list(notices)} if tables == 'emnotice' and notices else None
   v.pgmget = pgmget
   return v


def run(module, argv, **kw):
   """Run the view; return (its queries, the ViewError message)."""
   v = make_view(module, **kw)
   with pytest.raises(ViewError) as err:     # the fake DB has no usage
      v.run_view(argv)
   return v.queries, str(err.value)


@pytest.mark.parametrize('module', TOOLS)
def test_option_tables_are_consistent(module):
   """Every condition option maps to a field or is handled on its own (-E/-I, flags)."""
   v = make_view(module)
   vusg = v.VUSG
   for opt in vusg['ACND'] + vusg['RCND']:
      assert opt in vusg['OPTS'] and opt in vusg['CNDS'] and opt in v.SNS, opt
   for opt in vusg['CNDS']:
      assert opt in vusg['OPTS'] and (opt in v.SNS or opt in vusg['NOPT']), opt
   for opt in vusg['NOPT']:
      assert opt not in v.SNS, opt


@pytest.mark.parametrize('module', ['viewallusage', 'viewwebusage', 'viewordusage', 'viewrqstusage',
                                    'viewtdsusage', 'viewosdfusage', 'viewawsusage', 'viewcodusage'])
def test_notice_dates(module):
   queries, _ = run(module, ['-C', 'TH', '-y', '2025', '-E', '2025-01-01', '2025-02-01', '-t', 'd627000'])
   assert queries[0] == ('emnotice', "dsid = 'd627000' AND date BETWEEN '2025-01-01' AND '2025-02-01'")
   tables, cond = queries[1]
   # distinct recipients: a user who received both notices counts each usage row once
   assert '(SELECT DISTINCT email FROM emreceive WHERE emid IN (7, 8)) emreceive' in tables
   assert tables.count('emreceive') == 2 and '.email = emreceive.email' in cond and 'emid' not in cond


@pytest.mark.parametrize('module', ['viewallusage', 'viewwebusage', 'viewrqstusage', 'viewtdsusage',
                                    'viewosdfusage', 'viewawsusage', 'viewcodusage'])
def test_notice_ids(module):
   queries, _ = run(module, ['-C', 'TH', '-y', '2025', '-I', '7', '8', '-t', 'd627000'])
   assert queries[0] == ('emnotice', "dsid = 'd627000' AND emid IN (7, 8)")
   assert '(SELECT DISTINCT email FROM emreceive WHERE emid IN (7, 8)) emreceive' in queries[1][0]


def test_notice_start_date_only_and_none_found():
   queries, msg = run('viewallusage', ['-C', 'TH', '-y', '2025', '-E', '2025-01-01', '-t', 'd627000'], notices=())
   assert queries == [('emnotice', "dsid = 'd627000' AND date >= '2025-01-01'")]
   assert 'No Email Notice sent' in msg


def test_notice_ids_must_be_integers():
   queries, msg = run('viewallusage', ['-C', 'TH', '-y', '2025', '-I', '7;', '-t', 'd627000'])
   assert not queries and 'must be integers' in msg


def test_order_v_is_an_order_number_list():
   queries, _ = run('viewordusage', ['-C', 'TH', '-y', '2025', '-v', 'ORD1', 'ORD2'])
   assert "(order_number = 'ORD1'  OR order_number = 'ORD2')" in queries[0][1]


def test_all_ip_range():
   queries, _ = run('viewallusage', ['-C', 'TH', '-y', '2025', '-V', '1.2.3.4', '1.2.3.9'])
   assert "(ip BETWEEN '1.2.3.4' AND '1.2.3.9')" in queries[0][1]


@pytest.mark.parametrize('module', ['viewtdsusage', 'viewosdfusage', 'viewawsusage', 'viewcodusage'])
def test_specialist_is_quoted(module):
   queries, _ = run(module, ['-C', 'TH', '-y', '2025', '-S', 'ZJI'])
   assert "(specialist = 'zji')" in queries[0][1]


def test_check_batch_ids():
   queries, _ = run('viewcheckusage', ['-C', 'LH', '-y', '2025', '-b', '12', '13'])
   assert '(bid = 12  OR bid = 13)' in queries[0][1]


@pytest.mark.parametrize('module, argv', [
   ('viewallusage', ['-n', '5']), ('viewcodusage', ['-n', '5']), ('viewcheckusage', ['-l', '5']),
])
def test_stray_options_are_unknown(module, argv):
   _, msg = run(module, ['-C', 'TH', '-y', '2025'] + argv)
   assert 'Unknown Option' in msg
