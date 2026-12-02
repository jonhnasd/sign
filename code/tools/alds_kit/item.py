# -*- coding: utf-8 -*-
"""item —— 商品读写的最小封装（唯一实现）。

为什么单独一层：`get_item` 返回结构有两层 data 包裹（`data.data`），
旧代码在 create_from_pno 里叫 `_item_of`、在 deploy 里叫 `_dd`，各写一遍。
这里给一个名字，后续新代码只用这里的。
"""
import json

import agiso_direct as A


def ok(r):
    """阿奇索接口成功判据：data.isSuccess（不是 HTTP 200）。"""
    return bool((r.get('data') or {}).get('isSuccess'))


def item_of(gid, draft=False):
    """读商品全量（已解包 data.data）。读不到返回 {}，由调用方判错。"""
    r = A.get_item(str(gid), draft=draft)
    d = (r or {}).get("data") or {}
    return d.get("data") or d


def set_images(gid, urls):
    """只改图片字段（imgUrls + imgList 同步），其余原样回传。

    🔴 必须两个字段一起改：只改 imgUrls 而 imgList 不同步，回读会不一致。
    """
    it = item_of(gid)
    if not it.get("title"):
        raise RuntimeError("读商品 %s 失败，无法改图片" % gid)
    it["imgUrls"] = list(urls)
    it["imgList"] = [{"imgUrl": u} for u in urls]
    return A.edit_item(it)


def image_urls(gid):
    return list((item_of(gid) or {}).get("imgUrls") or [])


def set_sku_images(gid, images, property_text=None, dry=False):
    """给每个规格值配一张图（阿奇索商品级 propertyImages / 闲鱼销售属性图片）。

    🔴 2026-11-24 实测：阿奇索 SKU 图片不是 itemSkuList 字段，而是**商品级**
    `propertyImages`（闲鱼叫「销售属性图片」，提交后闲鱼端显示为
    `itemDO.skuList[i].propertyImage.url`）。SPA 提交逻辑见 `_goodsRelease.js`：
    `iu.propertyImages = Te`，元素结构 {propertyText, valueText, imageId, ossKey, url}。

    images 参数（每个规格值一张图，两种来源之一）：
      [{"value":"周卡", "path":"C:/a.png"}, ...]              → 本地文件，自动上传
      [{"value":"周卡", "url":"https://...", "imageId":"1", "ossKey":"..."}] → 已有元数据直接用

    dry=True 只构造返回、不提交 Edit；否则读全量 → 改 propertyImages → Edit 整份提交。
    返回：构造好的 propertyImages 数组。
    """
    from . import media as M
    it = item_of(gid)
    sps = it.get("saleProperties") or []
    if not sps:
        raise RuntimeError("商品 %s 无规格(saleProperties)，无法配 SKU 规格图" % gid)
    prop_name = property_text or sps[0]["name"]
    valid = set()
    for sp in sps:
        for v in (sp.get("values") or []):
            valid.add(str(v))
    prop_images = []
    for im in images:
        val = str(im["value"])
        if val not in valid:
            print("  ⚠️ 规格值 %r 不在商品规格(%s)里，跳过" % (val, "/".join(sorted(valid))))
            continue
        if dry:
            # dry：不真正上传，仅占位回显，供调用方预览
            prop_images.append({"propertyText": prop_name, "valueText": val,
                                "imageId": im.get("imageId") or "(dry)",
                                "ossKey": im.get("ossKey") or "(dry)",
                                "url": im.get("path") or im.get("url") or "(dry)"})
            continue
        if im.get("path"):
            d = M.upload_file_detail(im["path"])
        elif im.get("url") and im.get("ossKey"):
            d = {"url": im["url"], "imageId": im.get("imageId"),
                 "ossKey": im["ossKey"], "agisoImgUrl": im["url"]}
        else:
            print("  ⚠️ 规格值 %r 缺 path（或 url+ossKey），跳过" % val)
            continue
        prop_images.append({"propertyText": prop_name, "valueText": val,
                            "imageId": d["imageId"], "ossKey": d["ossKey"],
                            "url": d["url"]})
    if dry:
        return prop_images
    if not prop_images:
        raise RuntimeError("没有可提交的规格图（images 为空或全部被跳过）")
    it["propertyImages"] = prop_images
    r = A.edit_item(it)
    if not ok(r):
        raise RuntimeError("Edit 提交 propertyImages 失败: " + json.dumps(r, ensure_ascii=False)[:200])
    return prop_images
