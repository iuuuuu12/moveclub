import os, json, unittest, sys
from pathlib import Path
from io import BytesIO
from unittest.mock import Mock, patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
import meals

class Failure(Exception):
    status=429

@patch.dict(os.environ,{'DEEPSEEK_API_KEY':'mock'})
class ScanTests(unittest.TestCase):
    def setUp(self):
        self.cloud=Mock(Failure=Failure)
        self.item=dict(name='米饭',grams=150,kcal=130,protein=2.7,carbs=28,fat=0.3)
        self.body=dict(photo='/9j/2Q==',provider='deepseek')

    def scan(self):
        return meals.route('test','/api/meals/suggest','POST',self.body,cloud=self.cloud)[1]

    @patch('meal_deepseek.urlopen')
    def test_analysis(self, request):
        result={'items':[self.item]}
        choice={'finish_reason':'stop','message':{'content':json.dumps(result)}}
        request.return_value=BytesIO(json.dumps({'choices':[choice]}).encode())
        self.assertEqual(self.scan()['items'],[self.item])
        self.cloud.limited.assert_called_with('meal-deepseek','test',12,86400)
        req=request.call_args.args[0]
        self.assertEqual(req.full_url,'https://api.deepseek.com/chat/completions')
        self.assertEqual(json.loads(req.data)['model'],'deepseek-flash')
        self.assertNotIn(b'mock',req.data)

    @patch('meal_vision.suggest',return_value=[0])
    @patch('meal_deepseek.analyze')
    def test_fallback(self,analyze,local):
        self.body.pop('provider')
        self.assertEqual(self.scan()['matches'],[0])
        analyze.assert_not_called()
        self.body['provider']='deepseek'
        analyze.return_value=[dict(self.item,protein=-1)]
        self.assertEqual(self.scan()['matches'],[0])
        analyze.side_effect=TimeoutError()
        self.assertEqual(self.scan()['matches'],[0])
        self.cloud.limited.side_effect=[None,Failure()]
        self.assertEqual(self.scan()['matches'],[0])
        self.assertEqual(analyze.call_count,2)

if __name__=='__main__':
    unittest.main()
