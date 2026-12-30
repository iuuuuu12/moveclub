"""Private nutrition diary for the authenticated account."""
import base64
import json
import re
import secrets
import time
from datetime import date
from urllib.parse import parse_qs, urlparse
import meal_vision
import meal_deepseek

def checked_day(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError()
    return value

def photo_bytes(value):
    if not isinstance(value, str) or len(value) > 700000:
        raise ValueError()
    raw = base64.b64decode(value, validate=True)
    if not raw.startswith(b'\xff\xd8\xff') or not raw.endswith(b'\xff\xd9'):
        raise ValueError()
    return raw

def validate(body):
    slot = body.get('slot')
    items = body.get('items')
    if type(slot) is not int or not 0 <= slot <= 3 or not isinstance(items,list) or not 1 <= len(items) <= 30:
        raise ValueError()
    clean = []
    for food in items:
        if not isinstance(food,dict):
            raise ValueError()
        name, grams, kcal = (food.get(k) for k in ('name','grams','kcal'))
        if not isinstance(name,str) or not 1 <= len(name.strip()) <= 40:
            raise ValueError()
        if type(grams) is not int or not 1 <= grams <= 5000 or type(kcal) is not int or not 0 <= kcal <= 900:
            raise ValueError()
        entry = dict(name=name.strip(), grams=grams, kcal=kcal)
        nutrients = ('protein','carbs','fat')
        if any(k in food for k in nutrients):
            for k in nutrients:
                value = food.get(k)
                if type(value) not in (int,float) or not 0 <= value <= 100:
                    raise ValueError()
                entry[k] = round(value,1)
            if sum(entry[k] for k in nutrients) > 101:
                raise ValueError()
        clean.append(entry)
    photo = body.get('photo','')
    if photo != '':
        photo_bytes(photo)
    return dict(day=checked_day(body['day']),slot=slot,items=clean,photo=photo)

def route(uid, url, method, body, *, db=None, cloud=None):
    path = urlparse(url).path
    if path == '/api/meals/suggest' and method == 'POST':
        if cloud:
            cloud.limited('meal-scan',uid,60,3600)
        raw = photo_bytes(body['photo'])
        if body.get('provider') == 'deepseek' and cloud and meal_deepseek.enabled():
            try:
                cloud.limited('meal-deepseek',uid,12,86400)
                candidates = meal_deepseek.analyze(body['photo'],body.get('language'))
                if candidates:
                    validated = validate(dict(items=candidates,slot=0,day=date.today().isoformat()))
                    return 200, {'provider':'deepseek','items':validated['items']}
            except cloud.Failure as exc:
                if exc.status != 429:
                    raise
            except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
                pass  # No retries or upstream diagnostics. Continue with offline recognition.
        try:
            return 200, {'provider':'local','matches':meal_vision.suggest(raw)}
        except (ImportError, OSError, RuntimeError):
            return 503, {'error':'本地识别暂不可用，请手动选择食物'}
    if path != '/api/meals':
        return 404, {'error':'接口不存在'}
    if method == 'GET':
        day = checked_day(parse_qs(urlparse(url).query)['day'][0])
        if cloud:
            rows = cloud.rows('meals',user_id='eq.'+uid,day='eq.'+day,
                              select='id,day,slot,items,photo',order='created,id')
        else:
            rows = [dict(row,items=json.loads(row['items'])) for row in db.execute(
                'SELECT id,day,slot,items,photo FROM meals WHERE user_id=? AND day=? ORDER BY created,id',(uid,day))]
        return 200, {'meals':rows,'foods':meal_vision.FOODS,'deepseek':bool(cloud and meal_deepseek.enabled())}
    ident = body.get('id')
    if ident is not None and (not isinstance(ident,str) or not re.fullmatch('[0-9a-f]{32}',ident)):
        raise ValueError()
    deleting = body.get('action') == 'delete'
    if deleting and not ident:
        raise ValueError()
    if cloud:
        cloud.limited('meal-write',uid,120,3600)
    data = {} if deleting else validate(body)
    if not ident:
        ident = secrets.token_hex(16)
        data.update(id=ident,user_id=uid,created=int(time.time()*1000))
        if cloud:
            cloud.insert('meals',data)
        else:
            db.execute('INSERT INTO meals VALUES (:id,:user_id,:day,:slot,:items,:photo,:created)',
                       dict(data,items=json.dumps(data['items'])))
    else:
        if cloud:
            filters = dict(id='eq.'+ident,user_id='eq.'+uid)
            changed = cloud.delete('meals',**filters) if deleting else cloud.patch('meals',data,**filters)
        elif deleting:
            changed = db.execute('DELETE FROM meals WHERE id=? AND user_id=?',(ident,uid)).rowcount
        else:
            changed = db.execute('UPDATE meals SET day=:day,slot=:slot,items=:items,photo=:photo WHERE id=:id AND user_id=:uid',
                                 dict(data,id=ident,uid=uid,items=json.dumps(data['items']))).rowcount
        if not changed:
            return 404, {'error':'未找到这条饮食记录'}
    return 200, {'id':ident}
