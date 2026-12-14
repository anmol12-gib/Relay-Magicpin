import json
from pathlib import Path
from bot import compose

root = Path(__file__).parent / 'expanded'


def read(scope, key):
    return json.loads((root / scope / (key+'.json')).read_text(encoding='utf8'))


if __name__ == '__main__':
    pairs = json.loads((root/'test_pairs.json').read_text())['pairs']
    assert len(pairs)==30
    with (root.parent/'submission.jsonl').open('w',encoding='utf8') as out:
        for pair in pairs:
            m = read('merchants',pair['merchant_id'])
            c = read('customers',pair['customer_id']) if pair['customer_id'] else None
            t = read('triggers',pair['trigger_id'])
            msg = compose(read('categories',m['category_slug']),m,t,c)
            print(json.dumps(dict(test_id=pair['test_id'],**msg),ensure_ascii=False),file=out)
