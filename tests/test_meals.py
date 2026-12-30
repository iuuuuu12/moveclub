"""Isolated in-memory tests for meal data and scope."""
import sqlite3
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
import meals

class MealTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.execute('CREATE TABLE meals(id TEXT PRIMARY KEY,user_id TEXT,day TEXT,slot INTEGER,items TEXT,photo TEXT,created INTEGER)')
        self.entry = dict(day='2026-12-29',slot=0,items=[dict(name='米饭',grams=150,kcal=130)])

    def request(self,uid,body=None,day='2026-12-29'):
        return meals.route(uid,'/api/meals?day='+day,'GET' if body is None else 'POST',body or {},db=self.db)

    def test_isolation_edit_and_delete(self):
        ident = self.request('a',self.entry)[1]['id']
        self.assertEqual(self.request('b')[1]['meals'],[])
        self.assertEqual(self.request('a',day='2026-12-28')[1]['meals'],[])
        edit = dict(self.entry,id=ident,slot=2)
        delete = dict(id=ident,action='delete')
        self.assertEqual(self.request('b',edit)[0],404)
        self.assertEqual(self.request('b',delete)[0],404)
        self.assertEqual(self.request('a',edit)[0],200)
        self.assertEqual(self.request('a')[1]['meals'][0]['slot'],2)
        self.assertEqual(self.request('a',delete)[0],200)
        self.assertFalse(self.request('a')[1]['meals'])

    def test_invalid(self):
        for invalid in [dict(day='2026-02-29'),dict(slot=4),dict(photo='invalid'),dict(items=[]),
                        dict(items=[dict(name='a',grams=-1,kcal=100)]),dict(items=[dict(name='a',grams=50,kcal=901)])]:
            with self.assertRaises(ValueError):
                self.request('a',dict(self.entry,**invalid))

if __name__=='__main__':
    unittest.main()
