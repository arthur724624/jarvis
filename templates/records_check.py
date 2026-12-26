from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
import app


class Records(unittest.TestCase):
    def test_storage(self):
        fields=json.loads((app.ROOT/'schema.json').read_text(encoding='utf8'))['fields']
        row=[f['choices'][0] if f['kind']=='select' else
             {'date':'2026-02-01','number':'1.3','checkbox':True,'text':'sample'}[f['kind']] for f in fields]
        with TemporaryDirectory() as folder:
            path=Path(folder)/'test.db'
            self.assertEqual(app.records(path,fields)['rows'],[])
            app.records(path,fields,dict(rows=[row],version=0))
            self.assertEqual(app.records(path,fields)['rows'],[row])
            for bad in (dict(version=0,rows=[]),dict(version=1,rows=[[]])):
                with self.assertRaises(ValueError):
                    app.records(path,fields,bad)
            row[next(i for i,f in enumerate(fields) if f['kind']=='text')]='updated'
            self.assertEqual(app.records(path,fields,dict(version=1,rows=[row]))['rows'],[row])
            self.assertEqual(app.records(path,fields,dict(version=2,rows=[]))['rows'],[])


if __name__=='__main__':
    unittest.main()
