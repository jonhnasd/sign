# -*- coding: utf-8 -*-
"""新建宝贝（显式档位计划版）—— 2026-11-25 新增

为什么要有这个脚本（不改 create_from_pno.py，只复用它的现成函数）：
  create_from_pno 的档位列表由 `product_family()` 从**单个账号**的同前缀标题推出来，
  三个业务口子它表达不了：
    ① 同一宝贝里混用两家货源（如「志远主档 + 商战补稀缺档」）→ skus_from_family 不带 acct；
    ② 剔除同产品线里**不该混**的档（次数卡 vs 不限次 vs 储时卡，标题前缀相同但权益不同）；
    ③ 单品豁免成本/售价闸（spec 级 sku_cost_max / sku_price_max）。
  先用 create_from_pno 建品再改 spec 重跑 deploy，会出现「错档已经上架」的窗口期，
  所以这里把顺序改成：写好最终 spec → 建草稿 → 发布 → 一次 deploy 到位。

复用（不修改）：create_from_pno.build_payload / insert_draft_with_retry /
              do_publish_with_retry / title_from_plan / _typed_sku_names
新增：本脚本只负责「按计划写 spec + 串起既有步骤」。

用法：
  python new_by_plan.py --plan plan.json --dry     # 只打印计划与将要发的 spec，不写线上
  python new_by_plan.py --plan plan.json --go      # 真跑：建草稿→发布→deploy 一条龙
  python new_by_plan.py --plan plan.json --go --only 哈啰单车    # 只跑某一件
"""
import argparse
import json
import os
import subprocess
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import agiso_direct as A            # noqa: E402
import create_from_pno as C          # noqa: E402
import alds_dict as D                # noqa: E402

CATALOG_CACHE = {}


def catalog(acct, keyword=''):
    """(账号, 关键词) → 货源目录，带缓存。"""
    key = (int(acct), str(keyword))
    if key not in CATALOG_CACHE:
        CATALOG_CACHE[key] = A.get_supplier_products(int(acct), keyword) or []
    return CATALOG_CACHE[key]


def pick(acct, pno):
    """从缓存目录里取某个 pno 的货源记录。"""
    pno = str(pno)
    for lst in CATALOG_CACHE.values():
        for x in lst:
            if str(x.get('productNo')) == pno:
                return x
    return None


def build_family(item):
    """把计划里用到的每个货源记录收集起来（供档位名反推产品线前缀用）。"""
    fam, missing = [], []
    for s in item.get('skus') or []:
        rec = pick(s.get('acct'), s.get('pno'))
        if rec is None:
            lst = catalog(s.get('acct'), s.get('keyword') or '')
            rec = pick(s.get('acct'), s.get('pno'))
        if rec is None:
            missing.append('%s/%s' % (s.get('acct'), s.get('pno')))
        else:
            fam.append(rec)
    # 锚点货源也要在 family 里（title_from_plan / 档位名反推要用）
    anchor = pick(item['acct'], item['pno'])
    if anchor is None:
        anchor = {'productNo': item['pno'], 'productTitle': item.get('anchor_title') or '',
                  'productType': item.get('kind') == 'kaomi' and 2 or 1,
                  'productCost': item.get('anchor_cost')}
        fam.append(anchor)
    if missing:
        print('  ⚠️ 目录里没找到这些货源记录：%s' % ', '.join(missing))
    return fam


def template_of(gid, title=''):
    """取模板商品（类目/图片线路）。"""
    it = A.get_item(gid)
    tpl = ((it.get('data') or {}).get('data') or {})
    tpl['imgList'] = [{'imgUrl': u} for u in (tpl.get('imgUrls') or [])[:1]]
    tpl.setdefault('categoryName', '')
    tpl.setdefault('spBizType', '25')
    tpl.setdefault('categoryId', 50025461)
    tpl.setdefault('channelCatId', '35d467e7358057b0a7f7e02f36b0b49a')
    tpl.setdefault('divisionIdList', ['130000', '130300', '130304'])
    tpl.setdefault('itemBizType', 2)
    tpl.setdefault('logisticsMode', 4)
    tpl.setdefault('stuffStatus', 0)
    tpl.setdefault('tradeType', 0)
    tpl.setdefault('templateId', 0)
    tpl.setdefault('transportFee', '0')
    tpl.setdefault('divisionId', 0)
    tpl.setdefault('onlyTaskSelf', False)
    try:
        import category_route as _CAT
        cat = _CAT.resolve(tpl.get('categoryId'), tpl.get('channelCatId'), str(title or ''))
        tpl['categoryId'] = cat['categoryId']
        tpl['channelCatId'] = cat['channelCatId']
        if cat.get('spBizType'):
            tpl['spBizType'] = cat['spBizType']
    except Exception as e:
        print('  ⚠️ 类目线路判定失败（%s），沿用模板值' % str(e)[:60])
    return tpl


def make_spec(item, item_id, title, desc, family, template_img_url):
    kind = 'kaomi' if item.get('kind') == 'kaomi' else 'recharge'
    skus = []
    for s in item.get('skus') or []:
        skus.append({'val': str(s.get('val') or ''), 'pno': str(s.get('pno')),
                     'acct': int(s.get('acct') or item['acct'])})
    # 档位名补产品线类型词（⑲ 巡检要求），商战长标题会被收敛到 ≤20 字
    skus = C._typed_sku_names(skus, family)
    # 🔴 2026-11-19 铁律：档位跨单位（天+月）时 highest 会抛 SkuDisplayError →
    # 有月档自动切 highest_month（只锁月档最高），无月档回落 all（全档并列）。
    mode = item.get('main_image_sku_mode', 'highest')
    tmode = item.get('title_sku_mode', 'highest')
    units = C._sku_duration_units(skus)
    if len(units) > 1 and str(mode).lower() == 'highest':
        if 'month' in units:
            mode = tmode = 'highest_month'
            print('  [主图/标题] 档位单位混杂(%s)且有月档 → highest_month'
                  % '/'.join(sorted(units)))
        else:
            mode = 'all'
            print('  [主图] 档位单位混杂(%s)且无月档 → all' % '/'.join(sorted(units)))
    spec = {
        'goods': str(item_id or ''),
        'kind': kind,
        'acct': int(item['acct']),
        'pno': str(item['pno']),
        'property': '档位',
        'skus': skus,
        'allow_no_detail_text': True,
        'keyword': item.get('keyword', ''),
        'ref_title': item.get('ref_title', ''),
        '_note': '由 new_by_plan.py 生成（显式档位计划：逐档指定货源 + 单品闸门覆盖）',
    }
    for k in ('sku_cost_max', 'sku_price_max', 'title', 'desc', 'additional',
              'main_ref', 'account_label', 'title_sku_mode', 'main_image_sku_mode',
              'images_from_detail'):
        if item.get(k) not in (None, ''):
            spec[k] = item[k]
    if tmode != 'highest':
        spec['title_sku_mode'] = tmode
    if mode != 'highest':
        spec['main_image_sku_mode'] = mode
    if kind == 'recharge':
        label = item.get('account_label') or ''
        if label:
            spec['buyer_field'] = label
        if item.get('recharge_types'):
            spec['recharge_types'] = list(item['recharge_types'])
            spec['var_key'] = 'account'
            spec['var_name'] = '充值账号'
    if item_id:
        spec['main_image'] = item.get('main_image', 'replica')
        if template_img_url:
            spec['template_img_url'] = template_img_url
    return spec


def run_item(item, go=False):
    name = item.get('name') or item.get('pno')
    print('\n' + '=' * 78)
    print('▶ %s（锚点 %s pno=%s）' % (name, item.get('acct'), item.get('pno')))
    print('=' * 78)
    # 1. 货源记录
    catalog(item['acct'], item.get('keyword', ''))
    for s in item.get('skus') or []:
        catalog(s.get('acct'), s.get('keyword') or '')
    fam = build_family(item)
    prod = pick(item['acct'], item['pno'])
    if prod is None:
        raise RuntimeError('锚点货源找不到：%s/%s' % (item['acct'], item['pno']))
    print('  锚点货源：%s' % (prod.get('productTitle') or '')[:60])
    for s in item.get('skus') or []:
        rec = pick(s.get('acct'), s.get('pno')) or {}
        print('    · %-24s %s pno=%s 进价=%s'
              % (s.get('val'), D.ACCT_NAME.get(int(s['acct']), s['acct']),
                 s.get('pno'), rec.get('productCost')))

    # 2. 标题（默认按在售档位自动生成；计划里给了就用给的）
    args = types.SimpleNamespace(pno=str(item['pno']), acct=int(item['acct']),
                                  title=item.get('title', ''), desc=item.get('desc', ''),
                                  price=item.get('price', ''), outer_id=item.get('outer_id', ''),
                                  additional=item.get('additional', ''),
                                  title_sku_mode=item.get('title_sku_mode', 'highest'),
                                  main_image_sku_mode=item.get('main_image_sku_mode', 'highest'))
    title = item.get('title') or ''
    if not title:
        try:
            title = C.title_from_plan(prod, fam, args) or ''
        except Exception as e:
            print('  ⚠️ 标题自动生成失败（%s），用货源标题' % str(e)[:60])
    if not title:
        title = C.clean_title(str(prod.get('productTitle') or ''))[0]
    print('  标题：%s' % title)

    tpl = template_of(item['template_gid'], title)
    template_img_url = ((tpl.get('imgUrls') or tpl.get('imgList') or [''])[0] or '')
    if isinstance(template_img_url, dict):
        template_img_url = template_img_url.get('imgUrl') or ''

    payload, meta = C.build_payload(prod, int(item['acct']), str(item['pno']), tpl, args)
    print('  payload：%d 字段 | categoryId=%s | outerId=%s'
          % (len(payload), payload.get('categoryId'), payload.get('outerId')))

    spec = make_spec(item, None, title, item.get('desc', ''), fam, template_img_url)
    spec_path = os.path.join(HERE, 'spec_new_%s.json' % (item.get('slug') or item['pno']))
    with open(spec_path, 'w', encoding='utf-8') as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
    print('  spec（预写，goods 待填）：%s' % os.path.basename(spec_path))
    for s in spec['skus']:
        print('    · %-26s pno=%-8s acct=%s' % (s['val'], s['pno'], s['acct']))

    if not go:
        print('  [dry] 不写不发布不生图。')
        return {'name': name, 'dry': True}

    # 3. 建草稿 → 4. 发布
    r, err, final_title = C.insert_draft_with_retry(payload)
    print('\n  InsertDraft -> %s' % ('OK' if r else '失败: %s' % str(err)[:300]))
    if not r:
        return {'name': name, 'error': str(err)[:300]}
    did = None
    for x in C.drafts():
        if str(x.get('outerId')) == str(payload.get('outerId')):
            did = x.get('id')
            break
    print('  草稿 id = %s' % did)
    item_id = C.do_publish_with_retry(did, payload, final_title)
    print('  发布结果：itemId = %s' % item_id)
    if not item_id:
        fd = C.draft_fail_desc(did)
        print('  ❌ 发布失败：%s' % (fd or '未知（草稿留箱待查）'))
        return {'name': name, 'error': 'publish failed', 'draft': did}

    # 5. 用最终 spec 跑一条龙
    spec = make_spec(item, item_id, title, item.get('desc', ''), fam, template_img_url)
    with open(spec_path, 'w', encoding='utf-8') as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
    print('\n  [deploy] %s --go' % os.path.basename(spec_path))
    dr = subprocess.run([sys.executable, os.path.join(HERE, 'deploy.py'), spec_path, '--go'],
                        capture_output=True, text=True, timeout=1800,
                        encoding='utf-8', errors='replace')
    out = dr.stdout or ''
    print(out[-4000:] if len(out) > 4000 else out)
    if (dr.stderr or '').strip():
        print('[deploy stderr]', (dr.stderr or '')[-800:])
    print('  下一步核对：python onepipe_guard.py --inspect --gid %s' % item_id)
    return {'name': name, 'gid': item_id, 'spec': spec_path}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--plan', required=True)
    ap.add_argument('--go', action='store_true', help='真跑（缺省=预演）')
    ap.add_argument('--dry', action='store_true')
    ap.add_argument('--only', default='')
    a = ap.parse_args()
    plan = json.load(open(a.plan, encoding='utf-8'))
    items = plan.get('items') if isinstance(plan, dict) else plan
    results = []
    for item in items:
        if a.only and a.only != (item.get('name') or ''):
            continue
        if item.get('skip') and not a.only:
            print('\n⏭ %s 跳过：%s' % (item.get('name'), item.get('skip_reason') or '计划标记 skip'))
            results.append({'name': item.get('name'), 'skipped': item.get('skip_reason')})
            continue
        try:
            results.append(run_item(item, go=a.go and not a.dry))
        except Exception as e:
            print('\n❌ %s 失败：%s' % (item.get('name'), str(e)[:300]))
            results.append({'name': item.get('name'), 'error': str(e)[:300]})
    print('\n' + '=' * 78)
    print('汇总：')
    for r in results:
        print('  %-22s %s' % (r.get('name'), r.get('gid') or r.get('error') or 'dry'))


if __name__ == '__main__':
    main()
