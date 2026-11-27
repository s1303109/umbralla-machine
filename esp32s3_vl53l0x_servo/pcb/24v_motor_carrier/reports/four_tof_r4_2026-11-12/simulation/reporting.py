"""Generate offline human review artifacts from the actual R4 simulation output."""
import html,json,shlex

def write_report(r,here):
    circuit_count=r['ngspice_circuit_count']
    ic=r['four_ToF_I2C']['cases']
    def case(name,cap):return next(c for c in ic if c['name'].startswith('i2c_'+name+'_c'+str(cap)+'_') and c['each_stub_wire_resistance_ohm']==.1)
    good=case('two_4k7',100)['per_bus'][0]
    one=case('single_4k7',100)['per_bus'][0]
    heavy=case('two_4k7',400)['per_bus'][0]
    strong=case('negative_two_1k',100)['per_bus'][0]
    summary=[
        f'完成 {circuit_count} 份真實 ngspice deck；每份保留 .cir、執行 .log、原始 .dat、可讀 .csv。',
        f'兩片各 4.7kΩ 上拉並聯、100pF、短線模型：上升 {good["rise_30_70_ns"]:.1f}ns，符合假設下的 400kHz/300ns 邊緣條件。',
        f'只剩一顆 4.7kΩ、100pF：{one["rise_30_70_ns"]:.1f}ns；兩顆 4.7kΩ 並聯但 400pF：{heavy["rise_30_70_ns"]:.1f}ns，均超過 300ns。',
        f'兩顆 1kΩ 並聯低態吸電流 {strong["sink_current_mA"]:.2f}mA，超過本報告採用的 3mA 比較範圍；快速邊緣不代表上拉越強越好。',
        'XSHUT10/5/6 只能下拉或高阻釋放；採模組 native rail 上拉的假設模型，不把 VIN=3.3V 當成 XSHUT 高電位證明。',
        '抽象狀態模型確認兩 bus 均可依序配置原片 0x30、新片 0x31；MCU 單獨 reset 要處理無 XSHUT 的 ToF2 保留 0x30。',
        '3V3 負載掃描有正常與電壓不足例；開發板 LDO 能力未知，因此不保證能供應四片。',
        'GPIO2/Q2/K2、24V 電源與 D1 續流沿用可讀的通用元件模型並重新執行；不代表購買元件的精準型號、繼電器啟動或馬達啟動保證。'
    ]
    readme='''# R4 四顆 VL53L0X：離線電路與啟動條件驗證

**這是離線模擬，不是實機測試。`physical_test=false`。現有韌體完全未修改／編譯／燒錄，且不相容 R4。沒有開啟任何 USB、serial 或硬體裝置。**

PCB 拓樸為兩條 I²C，各接兩片：bus0 GPIO8/9 接 ToF1(XSHUT10)、ToF3(XSHUT5/J12)；bus1 GPIO11/12 接 ToF2(既有4pin，沒有XSHUT)、ToF4(XSHUT6/J13)。四片 VIN 組裝條件皆為3.3V；JP2/JP3 必須使用 1-2 shunt，仍存在的 5V 選擇腳不可選。J5/R4/R5 及 HC 網路已移除；本報告沒有 HC/ECHO 電路或模擬。

## 結果

'''+ '\n'.join('- '+x for x in summary)+f'''

## 輸入綁定與重現

- fresh R4 native netlist：`{r['netlist']}`
- SHA-256：`{r['netlist_sha256']}`
- 已檢查 {r['native_cad_binding']['named_endpoint_count']} 個具名端點、J3/J12/J13 INT=NC、ToF2無XSHUT、R1/R2/R3值與HC元件不存在。
- `results.json` 記錄本次PCB、SCH、PRO、design_contract與所有凍結非PCB檔案雜湊；模擬前後皆再次核對。`evidence_manifest.json` 覆蓋本目錄全部產物與來源，排除自身與Python cache。
- 原生審核雜湊：`{r['native_audit_sha256']}`。
- 需要 Python 3 標準函式庫與 ngspice 42；不需要 numpy、網路或韌體工具鏈。

```sh
cd {here}
{shlex.join(r['reproduction_command'])}
```

直接開啟 `demo.html` 可離線檢視波形、RC條件、位址狀態模型。所有圖嵌入HTML，不需CDN。原始波形在 `raw/`，電路原始碼在 `circuits/`，單張SVG在 `charts/`。

## 類比電路模型及限制

**I²C：** 兩條彼此獨立的 bus，每條有兩個模組上拉與線材支路，20pF MCU節點，總電容50/100/200/400/1000pF、每支線電阻0.1/10Ω。兩片上拉可能並聯；單片缺少上拉、弱上拉與過強上拉均納入。SDA與SCL使用同一類被動開漏電路的代表線；沒有模擬byte、ACK、clock stretching或測距。以NXP 30%至70%定義比較300ns(400kHz)、1000ns(100kHz)；3mA/0.4V是保守比較範圍。3.3V模型指主機端介面，仍假定模組具有適合的電位轉換或native上拉；僅VIN=3.3V不能證明此假設，不能把裸晶AVDD與模組VIN混同。實際模組上拉與線電容必須量測。1000pF為超出400pF例示範圍的負面情境，不能因降頻就自動宣告合格。

**XSHUT：** 理想20Ω下拉開關，釋放時接假定的模組 native 上拉(2.6/2.8/3.0V；4.7k/10k/47kΩ；50/1000pF)。主圖是2.8V/10k/100pF，並顯示初上電MCU尚未設定GPIO以及單獨reset期間的高阻狀態。缺上拉、錯接5V、3.3V主動推高對2.8V上拉、感測器上電但MCU斷電列為負例。ST資料指出裸晶I/O為failsafe，**沒有接到AVDD的保護二極體**；本模型不虛構此二極體。推高負例的回流只經假定模組上拉電阻；斷電MCU範例才使用明示的假定clamp。70%只是波形量測標記，不是假造的XSHUT VIH規格。電路無法證明韌體先前的boot GPIO狀態或外接模組電源延遲。

**3V3：** 四片各20/40/60mA、其它負載100/250mA、來源阻抗0.1/0.5/1Ω與10/47/220µF只是假設。步階增加兩片及四片同步額外電流，另掃描250/350/500/700mA假定供電上限。3.0V僅為比較標記，不是實際brownout模型。ST裸晶19mA典型、40mA尖峰也不能代替模組VIN電流或開發板LDO熱裕度。未建模真實LDO控制迴路、限流、dropout、熱保護、LCD與Wi-Fi突波；**不能得出四片一定供電足夠的結論**。

**GPIO2/Q2/K2與馬達：** R1=1.5kΩ、R2=47kΩ、R3=4.7kΩ與D1的A=GND/K=MOTOR_SW24來自R4 netlist。QGEN掃描BF60/200/600，模組輸入以500/1k/5k/open Ω等效，這不是繼電器線圈。正常推高GPIO2可下拉K2_IN，但假設reset時存在45k上拉可導致啟動；不同5V rail上電次序也保留負例。馬達例為8Ω/5mH、理想24V與理想接點、通用DGEN，忽略EMF、接點彈跳/電弧、溫升及寄生；1A供應上限例無法啟動8Ω負載的示例不是實際電源模型。

## 明示的抽象位址模型

`address_model.py` 是另外執行的 Python 狀態機，**不是真VL53L0X、I²C封包或現有韌體模擬**。所有地址使用7-bit：ST文件的8-bit write 0x52對應7-bit 0x29。

1. 在任何I²C交易前，先把GPIO10/5/6拉低，讓ToF1/3/4停止回應。
2. bus1只有ToF2仍上電：辨識預期0x29或0x30並確認裝置身份。若在0x29先改0x30；已是0x30則在該位址重新初始化。不能只盲目對0x29初始化；現有 `vl53l0x_create()` 固定從0x29建立，必須未來增加既有地址的attach/reinitialize支援，光probe不會修好目前driver。
3. bus0先釋放ToF1並等待boot，0x29→0x30；再釋放ToF3，0x29→0x31。
4. ToF2已固定0x30後，釋放ToF4，0x29→0x31。兩條bus可使用相同地址，因為電路彼此獨立。
5. 未找到ToF2、地址未知、身份不符須停止並診斷／全感測器電源循環；模型沒有假裝GPIO6能重置ToF2。

正例包含全上電、MCU單獨reset且ToF2保留0x30、初始化中斷且ToF2仍0x29。負例包含兩片同時以0x29回應、MCU reset後盲目0x29、未知ToF2地址及身份不符。模型假定XSHUT有效、地址可改與足夠boot等待；ST裸晶tBOOT最大1.2ms僅是參考，實際模組電源與韌體時序未驗證，停止既有ranging、通訊異常及bus recovery仍須未來韌體設計與實測。

## 官方依據與未確認項

來源全文保存在 `sources/`；`catalog.json`列出網址、版本、快取來源及雜湊。ST直連逾時，使用現有ST作者原文的distributor鏡像副本；NXP本次URL404，使用2026-11-01直接從官方取得的PDF，沒有把它說成今日重新下載。

- [ST VL53L0X datasheet](https://www.st.com/resource/en/datasheet/vl53l0x.pdf)：DocID029104 Rev2，p8上拉建議、p16 boot、p18地址、p22至24電氣。
- [ST AN4846](https://www.st.com/resource/en/application_note/an4846-using-multiple-vl53l0x-in-a-single-design-stmicroelectronics.pdf)：多片獨立XSHUT逐一啟用與改址。
- [NXP UM10204](https://www.nxp.com/docs/en/user-guide/UM10204.pdf)：Table10/11、§7.1上拉與rise time。
- [ESP32-S3 datasheet](https://www.espressif.com/sites/default/files/documentation/esp32-s3_datasheet_en.pdf)：官方直接下載；無法據此推定特定開發板LDO能力。

尚未確認：真實模組電路與native上拉電壓／阻值、實際線材電容、XSHUT與I²C實測波形、開發板LDO連續與尖峰餘裕、光學干擾、馬達啟動電流與接點／二極體溫升。現有韌體仍配置兩ToF與HC，因此 **R4目前只能作PCB與離線電路設計審查，不能宣告整機運作通過**。
'''
    (here/'README.md').write_text(readme)
    charts=''.join('<figure>'+p.read_text()+'<figcaption>'+html.escape(p.name)+'</figcaption></figure>' for p in sorted((here/'charts').glob('*.svg')))
    summary_html=''.join('<li>'+html.escape(x)+'</li>' for x in summary)
    doc='''<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>R4 四 ToF 離線模擬</title>
<style>body{font:16px/1.6 system-ui,sans-serif;max-width:1180px;margin:auto;padding:24px;background:#eef3f6;color:#213341}h1,h2{line-height:1.3}header,section,figure{background:white;border:1px solid #d4e0e5;border-radius:12px;padding:20px;margin:16px 0}.warning{border-left:7px solid #b83b32;background:#fff5ef}code{overflow-wrap:anywhere}table{border-collapse:collapse;width:100%;font-size:14px}td,th{border-bottom:1px solid #ddd;padding:8px;text-align:left}svg{width:100%;height:auto}select,input,button{font:inherit;padding:6px;margin:6px}details{margin:16px 0}pre{overflow:auto;max-height:380px;white-space:pre-wrap}figcaption{color:#667}.good{color:#087f54}.bad{color:#b33a25}.scroll{overflow:auto}</style>
<header><h1>R4：四顆 VL53L0X 離線電路驗證</h1><p class="warning"><strong>physical_test=false · 現有韌體未修改／編譯／燒錄，且不相容R4。</strong><br>真ngspice電路模型與抽象位址狀態機分開呈現；沒有硬體操作、感測器內部模型或測距模擬。</p><p>bus0 GPIO8/9：ToF1 XS10 + ToF3 XS5；bus1 GPIO11/12：ToF2 無XS + ToF4 XS6。四片VIN=3.3V組裝條件。HC接頭／分壓已移除。</p><ul>SUMMARY</ul><details><summary>輸入雜湊與範圍</summary><pre id="binding"></pre></details></header>
<section><h2>I²C 上拉與線材條件</h2><p>以下只篩選已執行的ngspice條件，沒有重新模擬。兩模組上拉並聯；每條bus實測電容與阻值仍未知。</p><label>時脈 <select id="speed"><option value="400">400 kHz / 300ns</option><option value="100">100 kHz / 1000ns</option></select></label><label>總電容 <select id="cap"><option value="all">全部</option><option>50</option><option selected>100</option><option>200</option><option>400</option><option>1000</option></select> pF</label><label>每支線阻抗 <select id="wire"><option>0.1</option><option>10</option></select> Ω</label><div class="scroll"><table><thead><tr><th>上拉組合</th><th>有效R</th><th>C</th><th>bus0 rise</th><th>bus1 rise</th><th>吸電流</th><th>假設條件判定</th></tr></thead><tbody id="rc"></tbody></table></div><p>「條件通過」仍須同時符合3mA/0.4V比較範圍及≤400pF，並不代表已驗證感測器通訊。</p></section>
<section><h2>位址與reset：抽象狀態模型</h2><p>不是感測器模型，也不是現有韌體執行。ToF2無XSHUT，MCU重置不保證它回到0x29。依序把原片設0x30、新片設0x31；未知位址或身份不符必須停下。</p><select id="scenario"></select><label>事件 <input id="event" type="range" min="0" max="1" value="0"></label><p id="stateout"></p><pre id="state"></pre></section>
<section><h2>3V3供電只有條件掃描</h2><p>未知開發板LDO能力；不可把某個假設模型的通過當成四片供電保證。3.0V只作比較標記。模組20/40/60mA為假設，60mA亦為壓力條件。</p><details><summary>展開供電掃描結果</summary><pre id="rail"></pre></details></section>
<section><h2>波形</h2><p>Q2、續流、兩bus I²C、XSHUT與3V3均來自本次ngspice。圖中的理想元件／參數不代表購買元件的精準模型。</p>CHARTS</section>
<section><h2>資料與重現</h2><p><a href="README.md">完整說明</a> · <a href="results.json">結果JSON</a> · <a href="evidence_manifest.json">檔案雜湊</a> · <a href="sources/catalog.json">官方來源索引</a> · <a href="run_simulation.py">執行腳本</a></p><p>本頁波形與資料全部嵌入，無CDN、無網路請求。raw/保存CSV/DAT/LOG；circuits/保存每份ngspice .cir。尚無實板供電、I²C/XSHUT量測、四ToF韌體或光學干擾驗證。</p></section>
<script id="result-data" type="application/json">DATA</script><script>
const r=JSON.parse(document.getElementById('result-data').textContent);const $=id=>document.getElementById(id);
$('binding').textContent=JSON.stringify({netlist:r.netlist,sha256:r.netlist_sha256,CAD:r.source_artifacts_sha256,checks:r.checks,scope:r.scope},null,2);
function rows(){const fast=$('speed').value==='400',cap=$('cap').value,wire=Number($('wire').value);$('rc').innerHTML=r.four_ToF_I2C.cases.filter(c=>(cap==='all'||c.total_bus_capacitance_pf==Number(cap))&&c.each_stub_wire_resistance_ohm===wire).map(c=>{const a=c.per_bus[0],b=c.per_bus[1];const ok=(fast?a.rise_meets_400kHz_300ns:a.rise_meets_100kHz_1000ns)&&a.within_3mA_and_0p4V_example_sink_envelope&&c.total_bus_capacitance_pf<=400;return `<tr><td>${c.name.split('_c')[0].slice(4)}</td><td>${c.effective_pullup_ohm.toFixed(0)} Ω</td><td>${c.total_bus_capacitance_pf} pF</td><td>${a.rise_30_70_ns.toFixed(1)} ns</td><td>${b.rise_30_70_ns.toFixed(1)} ns</td><td>${a.sink_current_mA.toFixed(2)} mA</td><td class="${ok?'good':'bad'}">${ok?'條件通過':'條件不合格'}</td></tr>`}).join('')};['speed','cap','wire'].forEach(id=>$(id).addEventListener('change',rows));rows();
r.address_state_model.cases.forEach((c,i)=>{const o=document.createElement('option');o.value=i;o.textContent=c.name;$('scenario').append(o)});
function state(){const c=r.address_state_model.cases[Number($('scenario').value)];$('event').max=c.events.length-1;const i=Math.min(Number($('event').value),c.events.length-1);$('stateout').textContent=`事件 ${i+1}/${c.events.length} · ${c.expected_success?'預期成功':'預期失敗'} · ${c.error||'所有活躍地址唯一'}`;$('state').textContent=JSON.stringify(c.events[i],null,2)};$('scenario').addEventListener('change',()=>{$('event').value=0;state()});$('event').addEventListener('input',state);state();$('rail').textContent=JSON.stringify(r.three_volt_three_load,null,2);
</script></html>'''
    data=json.dumps(r,ensure_ascii=False).replace('</',r'<\/')
    (here/'demo.html').write_text(doc.replace('SUMMARY',summary_html).replace('CHARTS',charts).replace('DATA',data))
