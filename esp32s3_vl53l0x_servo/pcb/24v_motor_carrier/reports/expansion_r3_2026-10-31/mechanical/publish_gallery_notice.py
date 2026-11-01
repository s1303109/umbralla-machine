"""Expose current R3 CAD drawings without relabelling historical 3D binaries."""
from pathlib import Path
import hashlib
import json
import re

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
VIS = PROJECT/'visualization3d'
REL = '../reports/expansion_r3_2026-10-31/mechanical/'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    ev = json.loads((HERE/'dimension_review_evidence.json').read_text())
    assert ev['source_pcb_sha256'] == sha(PROJECT/'esp32s3_24v_carrier.kicad_pcb')
    for filename in ['dimension_check_r3_1to1.pdf','dimension_check_r3_1to1_preview.png','pcb_front_r3.svg']:
        assert (HERE/filename).exists()
    binaries = {p.name:sha(p) for p in VIS.iterdir()
                if p.suffix in ['.blend','.blend1','.glb','.zip']}
    readme = VIS/'README.md'
    text = readme.read_text()
    text = re.sub(r'^# .*$', '# 整體實物外觀 3D 配置（歷史模型；另附 R3 孔位圖）',text,count=1,flags=re.M)
    banner = ('**目前 PCB 已進入 R3 擴充版：新增 J10 DHT11、J11 水位板與 J12 未來第三顆 ToF 的外接母座。** '
              f'最新位置與孔徑請看 [R3 1：1 尺寸 PDF]({REL}dimension_check_r3_1to1.pdf)、'
              f'[目前孔位預覽]({REL}dimension_check_r3_1to1_preview.png) 與 '
              f'[原生前視圖]({REL}pcb_front_r3.svg)。'
              'J12 與 HC-SR04 共用 GPIO5，必須先拔除 HC 再使用 ToF3，且第三顆 ToF 尚未實測。\n\n'
              '**版本提醒：下列五張 3D 圖、Blender／GLB 與模型 ZIP 仍是 R2 改版前的外觀快照，沒有加入 R3 的三組新母座、DHT11 或水位板。** '
              '這些二進位模型本次沒有重建，也不能用作 R3 孔位或製造證據。R2 已改為 2.54mm 的電力排母、15kΩ 的 R5 與 1.60mm 的 D1 孔徑，也未完整同步到舊模型。'
              '目前版本以 [PCB 說明](../README.md) 及新的原生 CAD／製造檢查為準。')
    marked = '<!-- R3_CURRENT_BEGIN -->\n'+banner+'\n<!-- R3_CURRENT_END -->\n\n'
    if '<!-- R3_CURRENT_BEGIN -->' in text:
        text = re.sub(r'<!-- R3_CURRENT_BEGIN -->.*?<!-- R3_CURRENT_END -->\n*',marked,text,count=1,flags=re.S)
    else:
        text = re.sub(r'\*\*版本提醒：.*?\n\n',marked,text,count=1,flags=re.S)
    readme.write_text(text)
    gallery = VIS/'gallery.html'
    html = gallery.read_text()
    html = re.sub(r'<title>.*?</title>','<title>ESP32-S3 R3 孔位核對與歷史 3D 圖集</title>',html,count=1)
    html = re.sub(r'<h1>.*?</h1>','<h1>ESP32-S3 R3 孔位與歷史 3D 配置</h1>',html,count=1)
    notice = ('<aside><strong>目前 R3 新增 J10 DHT11、J11 水位板及 J12 未來 ToF3 母座。</strong> '
              '上方最新孔位圖來自目前原生 PCB；下方五張 3D 圖及 Blender／GLB／ZIP 仍是 R2 改版前快照，未加入新母座或這兩片新模組，不能作 R3 製造依據。'
              'J12 與超聲波共用 GPIO5，兩者不得同時接入；第三顆 ToF 仍為未實測預留。請查看 '
              f'<a href="{REL}dimension_check_r3_1to1.pdf">R3 1：1 尺寸 PDF</a>、'
              f'<a href="{REL}pcb_front_r3.svg">R3 原生前視圖</a> 與 '
              '<a href="../README.md">目前 PCB 說明</a>。</aside>')
    html = re.sub(r'<aside>.*?</aside>',notice,html,count=1,flags=re.S)
    html = html.replace('<p>主載板、板上零件與九個外接裝置。點圖片可以放大；用 Blender 檔可旋轉及分別查看元件。</p>',
                        '<p>先看目前 R3 的實際孔位與新增母座；下方保留早期九個外接設備的 3D 外觀供參考。點圖片可以放大。</p>')
    current = (f'<figure id="r3-current"><img src="{REL}dimension_check_r3_1to1_preview.png" '
               'alt="目前 R3 原生 PCB 的一比一孔位圖，綠色標示新增 J10、J11、J12">'
               '<figcaption><strong>目前 R3：新增外接母座的實際孔位</strong>'
               'J10＝DHT11、J11＝水位板、J12＝未來 ToF3。這張是原生 CAD 尺寸圖；列印請使用上方 PDF 並選 100%。'
               '以下五張 3D 圖為歷史版本。</figcaption></figure>\n')
    if 'id="r3-current"' in html:
        html = re.sub(r'<figure id="r3-current">.*?</figure>\n',current,html,count=1,flags=re.S)
    else:
        html = html.replace('<div class="grid">',current+'<div class="grid">',1)
    gallery.write_text(html)
    assert {p.name:sha(p) for p in VIS.iterdir() if p.suffix in ['.blend','.blend1','.glb','.zip']} == binaries
    result = {'source_pcb_sha256':ev['source_pcb_sha256'],
              'historical_3d_binaries_unchanged':binaries,
              'updated_document_sha256':{p.name:sha(p) for p in [readme,gallery]},
              'current_native_mechanical_figure':'dimension_check_r3_1to1_preview.png',
              'scope':'Current R3 CAD drawing is linked; old 3D binary/render assets explicitly remain historical.'}
    (HERE/'gallery_update_evidence.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print('Gallery now distinguishes native R3 drawings from historical 3D assets.')


if __name__ == '__main__':
    main()
