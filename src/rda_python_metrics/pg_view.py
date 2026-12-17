###############################################################################
#     Title : pg_view.py
#    Author : Zaihua Ji,  zji@ucar.edu
#      Date : 09/24/2020
#             2025-03-27 transferred to package rda_python_metrics from
#             https://github.com/NCAR/rda-database.git
#             2025-12-16 convert to class PgView
#   Purpose : python library module to help routinely build and render usage
#             query views from PostgreSQL database rdadb
#    Github : https://github.com/NCAR/rda-python-metrics.git
###############################################################################
import os
import re
from decimal import Decimal
from rda_python_common.pg_util import PgUtil
from rda_python_common.pg_dbi import PgDBI

class ViewError(Exception):
   """A view could not be generated (bad options, no usage found, database error); raised by
   run_view() where the command line version prints the message and exits."""


class PgView(PgUtil, PgDBI):

   """Base class for building and rendering usage query views from PostgreSQL database rdadb."""

   def __init__(self):
      super().__init__()  # initialize parent class
      self.CAPTURE = False   # set by run_view(): keep the result instead of printing it, raise instead of exiting
      self.RESULT = None     # the result_table() of the last view, when CAPTURE is set
      self.LASTERR = None    # the last error or abort message logged while CAPTURE is set

   def run_view(self, argv):
      """Generate a view for a program (e.g. a web form) instead of the command line.

      Args:
         argv (list[str]): The view's options, exactly as on the command line, e.g.
            ['-C', 'TY', '-y', '2025', '-O', 'b'].

      Returns:
         dict: result_table() of the view.

      Raises:
         ViewError: Where the command line version would print a message and exit.
      """
      if not argv: raise ViewError("{}: no options given".format(getattr(self, 'pgname', 'view')))
      self.CAPTURE = True
      self.RESULT = self.LASTERR = None
      try:
         self.read_parameters(argv)
         self.start_actions()
      finally:
         self.CAPTURE = False   # pglog/pgexit/simple_output act as usual again
      return self.RESULT

   def pglog(self, msg, logact = None):
      """Log as PgLOG does; while CAPTURE is set, also remember error and abort messages."""
      if self.CAPTURE and logact is not None and logact&(self.ERRLOG|self.EXITLG):
         self.LASTERR = (msg or '').strip() or self.LASTERR
      return super().pglog(msg, logact)

   def pgexit(self, stat = 0):
      """Exit as PgLOG does, except while CAPTURE is set: then raise ViewError."""
      if self.CAPTURE:
         self.pgdisconnect()    # a failed query may leave the connection unusable
         raise ViewError(self.LASTERR or "{}: view failed".format(getattr(self, 'pgname', 'view')))
      return super().pgexit(stat)

   def result_table(self, params, flds, records, totals = None):
      """The view simple_output() would print, as data.

      Returns:
         dict: 'columns' (short field names, in order), 'titles', 'right' (True for numeric,
            right-justified columns), 'precision' (decimal places, 0 for none), 'rows' (lists
            of values; X is the row number) and 'totals' (a list, None where a column has no
            total, or None without totals).
      """
      cols = params['C'][0]
      data = cols.replace('X', '')
      rcnt = len(records[data[0]]) if data else 0
      alimit = int(params['A'][0]) if 'A' in params else 0
      if alimit > 0: rcnt = min(rcnt, alimit)   # -A: at most that many records; 0 = all, as simple_output()
      ret = {'columns': list(cols), 'titles': [], 'right': [], 'precision': [], 'rows': [], 'totals': None}
      for sn in cols:
         fld = flds[sn]
         ret['titles'].append(fld[0])
         ret['right'].append(fld[4] < 0 or fld[5] > 0)
         ret['precision'].append(fld[5] if fld[5] > 0 else 0)
      for j in range(rcnt):
         ret['rows'].append([j+1 if sn == 'X' else records[sn][j] for sn in cols])
      if totals:
         ret['totals'] = ['TOTAL' if sn == 'X' else totals.get(sn) for sn in cols]
      return ret

   def simple_output(self, params, flds, records, totals = None):
      """Generate a simple view without header and page information by using the passed in PgSQL query result."""
      if self.CAPTURE:
         self.RESULT = self.result_table(params, flds, records, totals)
         return
      cols = params['C'][0]
      ccnt = len(cols)        # get output dimensions
      sep = params['L'][0] if 'L' in params else '  '
      slen = len(sep)
      # get total line length, dynamically evaluating column lengths if column 4 in %FLDS is zero
      rcnt = linelen = 0
      if 'A' in params: rcnt = int(params['A'][0])
      for i in range(ccnt):
         if not (rcnt or cols[i] == 'X'): rcnt = len(records[cols[i]])
         fld = flds[cols[i]]
         if not fld[4]: fld[4] = self.get_column_length(fld[0], records[cols[i]])
         if linelen: linelen += slen
         linelen += abs(fld[4])
      # print position numbers for reference of read
      nstr = '123456789'
      nline = ''
      for i in range(0,linelen,10):
         nline += str(int(i/10)%10)
         if (linelen-i) < 10:
            nline += nstr[0:(linelen-i-1)]
         else:
            nline += nstr
      print(nline)
      # print column titles
      tline = ''
      for i in range(ccnt):
         if i: tline += sep    # delimiter to separate columns
         fld = flds[cols[i]]
         if fld[4] < 0 or fld[5] > 0:   # right justify
            tline += "{:>{}}".format(fld[0], abs(fld[4]))
         else:    # left justify
            tline += "{:{}}".format(fld[0], abs(fld[4]))
      print(tline)
      # print result now
      for j in range(rcnt):
         sline = ''
         for i in range(ccnt):
            fld = flds[cols[i]]
            if cols[i] == 'X':
               val = j+1
            else:
               val = records[cols[i]][j]
               if val is None:
                  if fld[4] < 0 or fld[5] > 0:
                     val = 0
                  else:
                     val = ' '
            if i > 0: sline += sep   # delimiter to separate columns
            if fld[5] > 0:           # right justify, numeric field with precision
               sline += "{:{}.{}f}".format(abs(val), fld[4], fld[5])
            elif fld[4] < 0:         # right justify, negative field size
               sline += "{:>{}}".format(str(val), -fld[4])
            elif i < (ccnt-1):     # left justify, normal display with trailing spaces
               sline += "{:{}.{}}".format(str(val), fld[4], fld[4])
            else:                    # normal display w/o trailing spaces
               sline += str(val)
         print(sline)
      if totals:
         print(''.join(['-']*linelen))
         sline = ''
         for i in range(ccnt):
            if i > 0: sline += sep   # delimiter to separate columns
            fld = flds[cols[i]]
            if cols[i] == 'X':
               sline += "{:{}}".format('TOTAL', abs(fld[4]))
               continue
            val = totals[cols[i]]
            if val is None:
               sline += "{:{}}".format(' ', abs(fld[4]))
               continue
            if fld[5] > 0:           # right justify, numeric field with precision
               sline += "{:{}.{}f}".format(abs(val), fld[4], fld[5])
            elif fld[4] < 0:         # right justify, negative field size
               sline += "{:>{}}".format(str(val), -fld[4])
            elif i < (ccnt-1):     # left justify, normal display with trailing spaces
               sline += "{:{}}".format(str(val), abs(fld[4]))
            else:                    # normal display w/o trailing spaces
               sline += str(val)
         print(sline)

   def set_data_unit(self, fld, unit, fname, origin = 0):
      """Change unit of data size and reset field length according to given data unit."""
      factor = {'B' : 1, 'K' : 100, 'M' : 1000000, 'G' : 1000000000,
                'T' : 1000000000000, 'P' : 1000000000000000}
      if unit == 'B':
         if re.match(r'^sum', fname):
            fld[0] = re.sub(r'^MB', 'B', fld[0], 1)
            fld[1] = fname
            fld[4] = -17
            fld[5] = -1
      elif unit == 'M':
         if not re.match(r'^sum', fname):
            fld[0] = re.sub(r'^B', 'MB', fld[0], 1)
      elif unit in factor:
         fld[0] = re.sub(r'^M{0,1}B', unit+'B', fld[0], 1)
      else:
         self.pglog("{}: Unknown unit must be in ({})".format(unit, ','.join(factor)), self.LGEREX)
      fact = factor[unit]      
      reverse = 0
      if origin:
         if fact >= origin:
            fact /= origin
         else:
            fact = origin/fact
            reverse = 1
      if fact > 1:
         fld[1] = "round({}{}{}, 4)".format(fname, '*' if reverse else '/', fact)
         fld[4] = -14
         fld[5] = 3
      return fld

   def expand_time(self, exps, records, params, expand):
      """Of dates, daterange, months or years."""
      get = 0
      opts = aold = aqtr = None
      for opt in exps:
         if opt == "D":
            get |= 1
            if 'D' in records: aold = records['D']
            opts = expand['D'][1]
         elif opt == "M":
            get |= 2
            if not aold and 'M' in records: aold = records['M']
            if not opts: opts = expand['M'][1]
         elif opt == "Y":
            get |= 4
            if not aold and 'Y' in records: aold = records['Y']
            if not opts: opts = expand['Y'][1]
         elif opt == "Q":
            get |= 8
            if 'Q' in records: aqtr = records['Q']
            if not opts: opts = expand['Q'][1]
      cqtr = 0
      qcond = cond = None
      for opt in opts:
         if opt in params:
            if opt == 'q':
               qcond = params[opt]
               cqtr = len(qcond)
            elif not cond:
               cond = params[opt]
               break
      if qcond and not cond:
         self.pglog("no zero usage on temporal condition of quarter only", self.LGWNEX)
      anew = []
      if cond:
         if opt == 'd':
            anew = cond
         elif opt == 'D':
            (start, end) = self.daterange(cond[0], cond[1])
            if not (end and start):
               self.pglog("Must specify valid start and end dates", self.LGWNEX)
            dy = dm = dd = 0
            if get&1:
               dd = 1
            elif get&10:
               dm = 1
            else:
               dy = 1
            date = start
            anew.append(date)
            while date < end:
               date = self.adddate(date, dy, dm, dd)
               anew.append(date)
         elif opt == 'm':
            if (get&1) == 0:
               anew = cond
            else:
               for month in cond:
                  for i in range(1, 29):
                     anew.append("{}-{:02}".format(month, i))
                  date = anew[27]
                  end = self.enddate(date, 0, 'M')
                  while date < end:
                     date = self.adddate(date, 0, 0, 1)
                     anew.append(date)
         elif opt == 'y':
            if (get&4) == 4:
               anew = cond
            else:
               for year in cond:
                  for j in range(1, 13):
                     month = "{}-{:02}".format(year, j)
                     if qcond:
                        qtr = int(j/3) + 1
                        i = 0
                        while i < cqtr:
                           if qcond[i] == qtr: break
                           i += 1
                        if i > cqtr: continue   # skip month not in included quarters
                     if get&1:
                        for i in range(1, 29):
                           anew.append("{}-{:02}".format(month, i))
                        date = anew[27]
                        end = self.enddate(date, 0, 'M')
                        while date < end:
                           date = self.adddate(date, 0, 0, 1)
                           anew.append(date)
                     else:
                        anew.append(month)
      elif records:
         anew = aold
      cnew = len(anew)
      aret = []
      for j in range(cnew):
         date = anew[j]
         if get&1 == 0:
            if get&2:  #get month
               ms = re.match(r'^(\d\d\d\d-\d\d)', date)
               if ms: date = ms.group(1)
            elif get&4:  #get year
               ms = re.match(r'^(\d\d\d\d)-(\d+)', date)
               if ms:
                  date = ms.group(1)
                  mn = int(ms.group(2))
                  if get&8:
                     qtr = mn - ((mn - 1)%3)  #first month of quarter
                     date = "{}-{}".format(date, qtr)
               else:
                  ms = re.match(r'^(\d\d\d\d)', date)
                  if ms:
                     date = ms.group(1)
                     if get&8 and aqtr:
                        qtr = 3*(aqtr[j]-1) + 1  #first month of quarter
                        date = "{}-{}".format(date, qtr)
         if date not in aret:
            aret.append(date)
      rets = {}
      for date in aret:
         if get&1:
            if 'D' not in rets: rets['D'] = []
            rets['D'].append(date)
         if get&2:
            ms = re.match(r'^(\d\d\d\d-\d\d)', date)
            if ms:
               if 'M' not in rets: rets['M'] = []
               rets['M'].append(ms.group(1))
         if get&4:
            ms = re.match(r'^(\d\d\d\d)', date)
            if ms:
               if 'Y' not in rets: rets['Y'] = []
               rets['Y'].append(ms.group(1))
         if get&8:
            ms = re.match(r'^\d\d\d\d-(\d+)', date)
            if ms:
               if 'Q' not in rets: rets['Q'] = []
               rets['Q'].append((int((int(ms.group(1)) - 1)/3) + 1))
      return rets

   def query_action(self, exps, records, expand, tables, cond):
      """The detail query action for expand_query()."""
      fields = ''
      for exp in exps:
         fields += ", " if fields else "DISTINCT "
         fields += "{} {}".format(expand[exp][2], exp)
      pgrecs = self.pgmget(tables, fields, cond, self.UCLWEX)
      cnew = self.hashcount(pgrecs, 1)
      cexp = len(exps)
      cret = 0
      rets = {}
      for i in range(cnew):
         j = 0
         while j < cret:
            k = 0
            while k < cexp:
               exp = exps[k]
               if self.pgcmp(pgrecs[exp][i], rets[exp][j]): break
            if k >= cexp: break
         if j >= cret:
            for k in range(cexp):
               exp = exps[k]
               if exp not in rets: rets[exp] = []
               rets[exp].append(pgrecs[exp][i])
            cret += 1
      return rets

   def join_query_tables(self, tblname, tablenames = '', joins = '', tbljoin = ''):
      """Build table name and join condition strings."""
      if not tablenames:
         return (tblname, "")
      elif tablenames.find(tblname) > -1:
         return (tablenames, joins)
      if not tbljoin: tbljoin = tablenames.split(', ')[0]
      cndstr = ''
      jfield = 'dsid'
      fmtstr = "{}.{} = {}.{}"
      if tblname == 'gofile':
         jfield = 'task_id'
      elif tblname == 'wfile':
         jfield = 'wid'
      elif tblname == 'user':
         jfield = 'uid'
      elif tblname == 'emreceive':
         jfield = 'email'
         if tbljoin == 'wusage':
            (tablenames, joins) = self.join_query_tables('wuser', tablenames, joins, tbljoin)
            tbljoin = 'wuser'
      elif tblname == 'ruser':
         jfield = 'email'
         if tbljoin == 'gotask': cndstr = " AND rdate <= DATE(completion_time) AND (end_date IS NULL OR end_date >= DATE(completion_time))"
      elif tblname == 'wuser':
         jfield = 'wuid'
         if tbljoin == 'wusage':
            fmtstr = "{}.{}_read = {}.{}"
         else:
            fmtstr = "{}.{}_request = {}.{}"
      elif tblname == 'search.datasets':
         if not self.PGLOG['NEWDSID']: fmtstr = "substring({}.{}, 3) = {}.{}"
         if tbljoin == 'gotask':
            (tablenames, joins) = self.join_query_tables('gofile', tablenames, joins, tbljoin)
            tbljoin = 'gofile'
      elif tblname == 'dsowner':
         cndstr = " AND priority = 1"
         if tbljoin == 'gotask':
            (tablenames, joins) = self.join_query_tables('gofile', tablenames, joins, tbljoin)
            tbljoin = 'gofile'
      elif tblname == 'wfpurge':
         jfield = 'index'
      tablenames += ', ' + tblname   # add to table name string
      if joins: joins += " AND "
      joins += fmtstr.format(tbljoin, jfield, tblname, jfield) + cndstr
      return (tablenames, joins)

   def expand_query(self, expid, records, params, expand, vusg = None, sns = None, flds = None):
      """Expand records via query action."""
      cols = params['C'][0]
      exps = []
      # gather the valid expands
      for opt in expand:
         fld = expand[opt]
         if not (fld[0] == expid and cols.find(opt) > -1): continue
         exps.append(opt)
      if not exps: return None
      if expid == "TIME": return self.expand_time(exps, records, params, expand)
      # check and join tables
      tables = joins = ''
      for opt in exps:
         fld = expand[opt]
         (tables, joins) = self.join_query_tables(fld[3], tables, joins)
      cond = ""
      opts = expand[exps[0]][1]
      for opt in opts:
         if opt not in params: continue
         sn = sns[opt]
         fld = expand[sn] if sn in expand else flds[sn]
         cond = self.get_view_condition(opt, sn, fld, params, vusg, cond)
         (tables, joins) = self.join_query_tables(fld[3], tables, joins)
      if joins and cond:
         cond = "{} AND {}".format(joins, cond)
      elif joins:
         cond = joins
      return self.query_action(exps, records, expand, tables, cond)

   def build_year_list(self, params, vusg):
      """Build year list for yearly tables for given temporal conditions."""
      yrs = []
      tcnd = vusg['TCND'] if 'TCND' in vusg else []
      rcnd = vusg['RCND'] if 'RCND' in vusg else []
      for opt in tcnd:
         if opt in params and params[opt]:
            svals = params[opt]
            lens = len(svals)
            vals = [0]*lens
            for i in range(lens):
               ms = re.match(r"^'*(\d\d\d\d)", svals[i])
               if ms: vals[i] = int(ms.group(1))
            if opt in rcnd:
               if lens == 1: vals.append(0)
               if not vals[0]: vals[0] = 2004
               if not vals[1]: vals[1] = int(self.curdate('YYYY'))
               for yr in range(vals[0], vals[1]+1):
                  if yr not in yrs: yrs.append(yr)
            else:
               for yr in vals:
                  if yr and yr not in yrs: yrs.append(yr)
      return yrs

   def evaluate_daterange(self, dates, dr, dt):
      """Evaluate daterange, remove/add quotes as needed; add time ranges on if dt is True."""
      if dates[0]:
         ms = re.match(r"^'(\w.+\w)'$", dates[0])
         if ms: dates[0] = ms.group(1)
      if dates[1]:
         ms = re.match(r"^'(\w.+\w)'$", dates[1])
         if ms: dates[1] = ms.group(1)
      if dr: dates = self.daterange(dates[0], dates[1])
      if dt: dates = self.dtrange(dates)
      if dates[0]: dates[0] = "'{}'".format(dates[0])
      if dates[1]: dates[1] = "'{}'".format(dates[1])
      return dates

   def get_view_condition(self, opt, sn, fld, params, vusg, cond = ''):
      """Get view condition."""
      cols = params['C'][0]
      if 'HCND' in vusg and vusg['HCND'].find(opt) > -1 and cols.find(sn) < 0:
         self.pglog("{}-{} Must be in FieldList: {} for Option -{}".format(sn, fld[0], cols, opt), self.LGWNEX)
      dt = True if 'TOPT' in vusg and opt in vusg['TOPT'] else False
      inputs = params[opt]
      if inputs[0] == '!':
         negative = 1
         inputs.pop(0)
      else:
         negative = 0
      vcond = ''
      if 'RCND' in vusg and vusg['RCND'].find(opt) > -1:  #build condition string for range options
         if len(inputs) == 1: inputs.append('')
         if opt == 'D': inputs = self.evaluate_daterange(inputs, True, dt)
         if inputs[0] and inputs[1]:
            if negative: vcond += 'NOT '
            vcond += "BETWEEN {} AND {}".format(inputs[0], inputs[1])
         elif inputs[0]:
            vcond = "{} {}".format('<' if negative else '>=', inputs[0])
         elif inputs[1]:
            vcond = "{} {}".format('>' if negative else '<=', inputs[1])
      elif 'ACND' in vusg and vusg['ACND'].find(opt) > -1:  #condition string for array options
         for input in inputs:
            if vcond: vcond += " {} {} ".format((" AND" if negative else " OR"), fld[2])
            if 'ECND' in vusg and vusg['ECND'].find(opt) > -1:
               if opt in 'mMyY': # year/month entered
                  if negative: vcond += 'NOT '
                  dates = self.evaluate_daterange([input, input], True, dt)
                  vcond += "BETWEEN {} AND {}".format(dates[0], dates[1])
               elif opt in 'dD' and dt: # date entered
                  if negative: vcond += 'NOT '
                  dates = self.evaluate_daterange([input, input], False, dt)
                  vcond += "BETWEEN {} AND {}".format(dates[0], dates[1])
               else:
                  self.pglog("-{}: NOT evaluable condition option".format(opt), self.LGEREX)
            elif 'SFLD' in vusg and vusg['SFLD'].find(sn) > -1 and re.search(r'[%_]', input):
               if negative: vcond += 'NOT '
               vcond += "LIKE " + input
            else:
               vcond += "{} {}".format('<>' if negative else '=', input)
      if vcond:
         if cond: cond += " AND "
         cond += "({} {})".format(fld[2], vcond)
      return cond

   def order_records(self, recs, oflds, cnt = 0):
      """Reorder expanded result."""
      if not cnt: cnt = self.hashcount(recs, 1)   
      if cnt < 2 or not oflds: return recs
      oary = []
      dary = []
      for oname in oflds:
         uname = oname.upper()
         if oname == uname:
            desc = 1
         else:
            desc = -1
         if uname in recs:
            oary.append(uname)
            dary.append(desc)
      if not oary: return recs
      srecs = [None]*cnt
      ocnt = len(oary)
      for i in range(cnt):
         srecs[i] = [None]*(ocnt+1)
         for j in range(ocnt):
            srecs[i][j] = recs[oary[j]][i]
         srecs[i][ocnt] = i
      srecs = self.quicksort(srecs, 0, cnt-1, dary, ocnt)
      # reset order of records according reordered srecs{}
      rets = {}
      for oname in recs:
         rets[oname] = [None]*cnt
         for i in range(cnt):
            j = srecs[i][ocnt]
            rets[oname][i] = recs[oname][j]
      return rets

   def get_country_name(self, cid):
      """For given country info to get long country name."""
      if not cid or len(cid) != 2: return cid
      pgrec = self.pgget("countries", "token", "domain_id = '{}'".format(cid), self.LGEREX)
      return (pgrec['token'] if pgrec else cid)

   def get_group_indices(self, grpids, dsids, indices):
      """Get group index array from given group IDs and dataset IDs."""
      cnd = self.get_field_condition("grpid", grpids, 1, 1)
      if dsids: cnd += self.get_field_condition("dsid", dsids, 1)
      if indices: cnd += self.get_field_condition("gindex", indices, 1)
      pgrecs = self.pgmget("dsgroup", "DISTINCT gindex", cnd, self.LGEREX)
      return (pgrecs['gindex'] if pgrecs else None)

   def expand_groups(self, indices, dsids, igid, ititle):
      """Expand groups to include IDs or titles or both."""
      if not indices: return None
      count = len(indices)
      sindices = []
      for i in range(count):
         sindices.append("{}".format(indices[i]))
         if indices[i]:
            pgrec = self.pgget("dsgroup", "grpid, title", "dsid = '{}' AND gindex = {}".format(dsids[i], indices[i]), self.LGEREX)
            if not pgrec: continue
            if igid and pgrec['grpid']: sindices[i] += "-" + pgrec['grpid']
            if ititle and pgrec['title']: sindices[i] += "-" + pgrec['title']
         else:
            if igid: sindices[i] += "-DATASET"
            if ititle: sindices[i] += "-The WHOLE DATASET"
      return sindices

   def notice_condition(self, dates, emids, dsid):
      """Create condition for emails of users being notified for data updates.

      Args:
         dates (list | None): -E StartDate [EndDate] of the email notices.
         emids (list | None): -I email notice IDs (emnotice.emid); used instead of dates when given.
         dsid (str): The -t dataset, quoted or not.

      Each caller has already joined "emreceive" to its usage table on email
      (join_query_tables). That table entry is replaced here by the DISTINCT emails
      that received the notices found, aliased emreceive, so a user who received
      several of the notices still counts each usage row once.

      Returns:
         str: '' (the condition is the join itself); exits if no notice is found.
      """
      cond = "dsid = '{}'".format(dsid.strip("'"))
      if emids:
         try:
            ids = [str(int(emid)) for emid in emids]
         except ValueError:
            return self.pglog("-I: email notice IDs must be integers: {}".format(' '.join(emids)), self.LGWNEX)
         cond += " AND emid IN ({})".format(', '.join(ids))
      elif dates:
         if len(dates) == 1 or not dates[1]:
            cond += " AND date >= '{}'".format(dates[0])
         else:
            cond += " AND date BETWEEN '{}' AND '{}'".format(dates[0], dates[1])
      pgrecs = self.pgmget("emnotice", "emid", cond, self.LGEREX)
      if not pgrecs or not pgrecs['emid']:
         return self.pglog("No Email Notice sent for " + cond, self.LGWNEX)
      ids = ', '.join(str(emid) for emid in pgrecs['emid'])
      recipients = "(SELECT DISTINCT email FROM emreceive WHERE emid IN ({})) emreceive".format(ids)
      self.tablenames = re.sub(r'(^|, )emreceive(?=,|$)', lambda ms: ms.group(1) + recipients, self.tablenames)
      return ''

   def include_historic_emails(self, emails, opt):
      """Get email list including historical ones."""
      elist = {}
      if not opt: opt = 3
      for email in emails:
         elist[email] = 1
         if opt&1:
            pgrec = self.pgget("user", "userno", "email = '{}'".format(email), self.LGEREX)
            if pgrec and pgrec['userno']:
               pgrecs = self.pgmget("user", "email", "userno = {} AND email <> '{}'".format(pgrec['userno'], email), self.LGEREX)
               if pgrecs:
                  for em in pgrecs['email']:
                     elist[em] = 1
         if opt&2:
            pgrec = self.pgget("ruser", "id", "email = '{}'".format(email), self.LGEREX)
            if pgrec and pgrec['id']:
               pgrecs = self.pgmget("ruser", "email", "id = {} AND email <> '{}'".format(pgrec['id'], email), self.LGEREX)
               if pgrecs:
                  for em in pgrecs['email']:
                     elist[em] = 1
      emails = list(elist)
      return emails

   def combine_hash(self, adict, bdict, gflds, sflds):
      """Combine two query dicts."""
      if not bdict: return adict
      if not adict: return bdict
      for fld in adict: adict[fld].extend(bdict[fld])
      if not gflds: return adict
      adict = self.order_records(adict, gflds)
      acnt = len(adict[gflds[0]])
      b = 0
      a = b+1
      while a < acnt:
         gsame = 1
         for fld in gflds:
            if adict[fld][a] != adict[fld][b]:
               gsame = 0
               break
         if gsame:  # same group records
            for fld in sflds: 
               adict[fld][b] += adict[fld][a]
               del adict[fld][a]
            for fld in gflds:
               del adict[fld][a]
            acnt -= 1
         b = a
         a = b+1
      return adict

   def compact_hash_groups(self, adict, gflds, sflds, dflds, totals):
      """Compact a dict by group fields to get distinct count and total sum."""
      bdict = {}
      ddict = {}
      tdict = {}
      acnt = self.hashcount(adict, 1)
      if gflds: adict = self.order_records(adict, gflds, acnt)
      for fld in dflds:
         bdict[fld] = [0]
         ddict[fld] = {adict[fld][0] : None}
      for fld in sflds:
         bdict[fld] = [adict[fld][0]]
      for fld in gflds:
         bdict[fld] = [adict[fld][0]]
      if totals != None:
         for fld in dflds:
            totals[fld] = 0
            tdict[fld] = {}
         for fld in sflds:
            totals[fld] = 0
         for fld in gflds:
            totals[fld] = None
      p = b = 0
      a = 1
      while a < acnt:
         gsame = True
         for fld in gflds:
            if adict[fld][a] != adict[fld][p]:
               gsame = False
               break
         if gsame:  # same group records
            for fld in sflds:
               if adict[fld][a]: bdict[fld][b] += adict[fld][a]
            for fld in dflds:
               ddict[fld][adict[fld][a]] = None
         else:
            for fld in dflds:
               if totals:
                  for dkey in ddict[fld]:
                     tdict[fld][dkey] = None
               bdict[fld][b] = len(ddict[fld])
               bdict[fld].append(0)
               ddict[fld] = {adict[fld][a] : None}
            for fld in sflds:
               if totals: totals[fld] += bdict[fld][b]
               bdict[fld].append(adict[fld][a])
            for fld in gflds:
               bdict[fld].append(adict[fld][a])
            b += 1
         p = a
         a += 1
      if totals:
         for fld in dflds:
            for dkey in ddict[fld]:
               tdict[fld][dkey] = None
            totals[fld] = len(tdict[fld])
         for fld in sflds:
            totals[fld] += bdict[fld][b]
      for fld in dflds:
         bdict[fld][b] = len(ddict[fld])
      return bdict

   def get_view_records(self, queries, totals = None):
      """Run a view's per-table queries and group their records as compact_hash_groups() does.

      Args:
         queries (list[tuple]): (tablenames, fieldnames, condition) for each table queried,
            e.g. one per yearly usage table.
         totals (dict | None): filled with the column totals, as compact_hash_groups() fills it;
            None for no totals (-w).

      Returns:
         dict: the records, column-oriented and ordered by the group fields.

      With distinct-count fields (self.dfields), the database groups and counts the records
      (see distinct_group_records()), so the raw records are never fetched.
      """
      if self.dfields: return self.distinct_group_records(queries, totals)
      records = None
      for (tbls, flds, cond) in queries:
         pgrecs = self.pgmget(tbls, flds, cond, self.UCLWEX)
         if pgrecs:
            if records:
               for fld in records: records[fld].extend(pgrecs[fld])
            else:
               records = pgrecs
      if not records: self.pglog("No Usage Found For Given Conditions", self.LGWNEX)
      if totals != None or len(queries) > 1:
         records = self.compact_hash_groups(records, self.gfields, self.sfields, self.dfields, totals)
      return records

   def distinct_group_records(self, queries, totals = None):
      """Group the records and count the distinct values in the database.

      The records a view with distinct-count fields (#UNIQUSER etc.) needs are grouped by the
      distinct fields too, so there can be millions of them; compact_hash_groups() would then
      need gigabytes of memory to count them. Here the queries become one subquery, and an
      outer query groups its records by the group fields only: sum() for the sum fields, and
      count(DISTINCT) for the distinct fields, plus one when a NULL is among the values, as
      compact_hash_groups() counts None as a value too. GROUPING SETS adds the totals row.

      Args, return value: as get_view_records().
      """
      gflds = self.gfields
      inner = ' UNION ALL '.join("({})".format(self.prepare_select(tbls, flds, cond))
                                 for (tbls, flds, cond) in queries)
      fields = list(gflds)
      for sn in self.sfields:
         fields.append("sum({0}) {0}".format(sn))
      for sn in self.dfields:
         fields.append("count(DISTINCT {0}) + max(CASE WHEN {0} IS NULL THEN 1 ELSE 0 END) {0}".format(sn))
      if gflds:
         gnames = ', '.join(gflds)
         if totals != None:
            fields.append("GROUPING({}) _gt".format(gnames))
            cond = "GROUP BY GROUPING SETS (({}), ())".format(gnames)
         else:
            cond = "GROUP BY " + gnames
      else:
         cond = "HAVING count(*) > 0"   # one row, and none without records
      pgrecs = self.pgmget("({}) q".format(inner), ', '.join(fields), cond, self.UCLWEX)
      if not pgrecs: self.pglog("No Usage Found For Given Conditions", self.LGWNEX)
      for sn in self.sfields:   # sum() of integers is a numeric in PostgreSQL; keep them integers
         pgrecs[sn] = [self.integral_value(v) for v in pgrecs[sn]]
      tidx = None
      if gflds and totals != None:
         gts = pgrecs.pop('_GT')
         tidx = next(i for i in range(len(gts)) if gts[i])   # the totals row
      elif totals != None:
         tidx = 0   # the only row is the totals row too
      if totals != None:
         for sn in gflds: totals[sn] = None
         for sn in self.sfields + self.dfields: totals[sn] = pgrecs[sn][tidx]
         if gflds:
            for sn in pgrecs: del pgrecs[sn][tidx]
      if gflds and not pgrecs[gflds[0]]: self.pglog("No Usage Found For Given Conditions", self.LGWNEX)
      if gflds: pgrecs = self.order_records(pgrecs, gflds)
      return pgrecs

   @staticmethod
   def integral_value(val):
      """An integer for a Decimal with no fraction digits (as sum() of integers returns)."""
      if isinstance(val, Decimal) and val.as_tuple().exponent >= 0: return int(val)
      return val
