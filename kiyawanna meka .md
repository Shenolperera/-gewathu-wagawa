# 🌱 City Farming 2026 (Профессионалы) — සම්පූර්ණ A–Z අත්පොත
### (Agroaspect CyberMax + Nextion 7" Intelligent Series)

> **මෙම අත්පොත කා සඳහාද?**
> මෙය ක්‍රමලේඛනය (Coding) හෝ Linux ගැන පෙර දැනුමක් නොමැති අයෙකුට වුවද, **Agroaspect CyberMax (Wiren Board 7)** කන්ට්‍රෝලර් එක, **7-inch Nextion (`NX8048P070-011R-Y`)** ටච් ස්ක්‍රීන් එක, **Web Dashboard** එක, සහ **Excel ආර්ථික වාර්තාව** යන මොඩියුල් 4ම Router එක හරහා සම්බන්ධ කර පණගැන්වීමට සහ විනිශ්චයකරුවන් (Experts) ඉදිරියේ විශ්වාසයෙන් ඉදිරිපත් කිරීමට සකස් කළ අවසන් මාර්ගෝපදේශයයි.

---

## 1. අපේ Hardware උපාංග 2 හඳුනාගනිමු

1. **Agroaspect CyberMax (Controller එක):**
   * මෙය සාමාන්‍ය Arduino එකක් **නොවේ** — මෙය **Wiren Board 7** පදනම් කරගත් **Linux (Debian)** කාර්මික පරිගණකයකි.
   * **වැදගත්:** Arduino IDE එකෙන් `.ino` කෝඩ් මෙයට Upload කරන්නේ **නැත**. අපේ Python Web Server එක (`app.py`) කෙලින්ම CyberMax එක ඇතුළේම Run වී, එහි ඇති **MQTT Broker** එක හරහා RS-485 රිලේ සහ සෙන්සර් පාලනය කරයි.
   * **ජාලය:** Ethernet (LAN) පෝට් 2ක්, Wi-Fi, සහ nano-SIM 2ක් ඇත.

2. **Nextion 7" ටච් ස්ක්‍රීන් එක (`NX8048P070-011R-Y`):**
   * විභේදනය (Resolution): **$800 \times 480$** (Intelligent Series, $128\text{ MB}$ Flash, UTF-8 රුසියානු අකුරු සහාය).
   * **⚠️ බල සැපයුම් අනතුරු ඇඟවීම:** මෙයට **DC 5V (අවම $1\text{ A}$ හෝ $2\text{ A}$)** පවර් සප්ලයි එකක් පමණක් දෙන්න. CyberMax එකේ $12\text{ V}$ හෝ $24\text{ V}$ බලය කිසිවිටෙක මෙයට සම්බන්ධ නොකරන්න!

---

## 2. අවසන් ෆයිල් ව්‍යුහය (`backup/`)

```text
backup/
├── dawasa 1/                           <-- මොඩියුල් A + C (CyberMax Linux වෙත Copy කරන ෆෝල්ඩරය)
│   ├── app.py                          (ප්‍රධාන Flask + MQTT + Nextion UTF-8 Server කෝඩ් එක)
│   ├── cityfarm.service                (Power දුන් ගමන් app.py ඉබේම Start වන Linux Service එක)
│   ├── requirements.txt                (අවශ්‍ය Python Libraries ලැයිස්තුව)
│   ├── system_state.json               (පද්ධතියේ ආරම්භක පිරිසිදු තත්ත්වය)
│   ├── events_log.csv                  (පද්ධති සිදුවීම් ලොග් ෆයිල් එක)
│   └── templates/
│       └── index.html                  (Dark Mode Web Dashboard එක)
│
├── dawasa 2/                           <-- මොඩියුල් B (7-inch Nextion HMI)
│   ├── Cityfarming_Module B_01.HMI     (800x480 Intelligent Series ප්‍රොජෙක්ට් ෆයිල් එක)
│   ├── Cityfarming_Module B_01.tft     (microSD මගින් 7" ඩිස්ප්ලේ එකට Flash කරන ෆයිල් එක)
│   └── ru.zi                           (UTF-8 රුසියානු ෆොන්ට් එක)
│
├── dawasa3/                            <-- පරණ Arduino කෝඩ් එක (Backup පමණයි - CyberMax සඳහා භාවිත නොවේ)
│
├── dawasa4/                            <-- මොඩියුල් D (Excel ආර්ථික ආකෘතිය)
│   ├── Cityfarming_Module_D_Ekonomika_2026.xlsx      (රුසියානු - ප්‍රධාන)
│   └── eng exel/Cityfarming_Module_D_Economics_2026_EN.xlsx (ඉංග්‍රීසි)
│
└── kiyawanna_meka.md                   <-- මෙම අත්පොත
```

---

## 3. උපාංග ලැබුණු පසු පියවරෙන් පියවර සැකසීම (Hardware Setup)

### පියවර 1: Nextion 7" ඩිස්ප්ලේ එකට `.tft` ෆයිල් එක Flash කිරීම
1. $32\text{ GB}$ හෝ ඊට අඩු microSD කාඩ් එකක් **FAT32** ලෙස Format කරන්න.
2. `dawasa 2/Cityfarming_Module B_01.tft` ෆයිල් එක **විතරක්** (වෙන කිසිම ෆයිල් එකක් නැතිව) microSD කාඩ් එකට Copy කරන්න.
3. විදුලිය විසන්ධි කර ඇති Nextion තිරයේ SD Slot එකට කාඩ් එක දමා **DC 5V ($1\text{ A}$–$2\text{ A}$)** බලය දෙන්න.
4. තිරයේ `100%` වී **`Update Successed!`** වැටුණු පසු පවර් ගලවා, SD කාඩ් එක ඉවත් කර, නැවත 5V බලය දෙන්න.
5. *පරීක්ෂාව:* `page0` තිරය පැහැදිලිව පෙනී, `Modes`, `Card`, `Relays` බට්න් ටච් කළ විට පිටු මාරු විය යුතුය.

### පියවර 2: CyberMax එක Router එකට සහ Nextion එකට සම්බන්ධ කිරීම
1. **Router සම්බන්ධතාවය:** CyberMax එකේ Ethernet (RJ45) පෝට් එකකින් LAN කේබලයක් Router එකට ගහලා, `GND` සහ `V1+` වෙත නියමිත DC බලය ලබා දෙන්න.
2. **IP ලිපිනය සොයාගැනීම:** Router Admin පිටුවෙන් (හෝ Angry IP Scanner මගින්) CyberMax / Wiren Board එකට ලැබුණු IP එක (උදා: `192.168.1.50`) බලාගන්න. Browser එකේ `http://192.168.1.50` විවෘත කළ විට Wiren Board Web UI එක Load විය යුතුය.
3. **Nextion ↔ CyberMax සම්බන්ධතාවය:**
   * USB-TTL Adapter එක හරහා Nextion තිරය CyberMax එකේ **USB** පෝට් එකට සම්බන්ධ කරන්න:
     * Nextion **`TX`** → Adapter **`RX`**
     * Nextion **`RX`** → Adapter **`TX`**
     * Nextion **`GND`** → Adapter **`GND`** (සහ 5V පවර් සප්ලයි `GND`)
   * Nextion **`+5V`** සඳහා වෙනම **DC 5V / 2A** ඇඩැප්ටරයක් සම්බන්ධ කරන්න.

### පියවර 3: `dawasa 1` ෆයිල් ටික CyberMax එකට දමා Auto-Start කිරීම
*(විකල්ප: `/api/economics` වෙබ් එකෙන්ම වැඩ කිරීමට `dawasa4/Cityfarming_Module_D_Ekonomika_2026.xlsx` ෆයිල් එකේ පිටපතක් `dawasa 1` ඇතුළටත් Copy කර තබන්න).*

1. ලැප්ටොප් එකේ Command Prompt (CMD) එක `backup` ෆෝල්ඩරය ඇතුළෙන් Open කර පහත Command එක දෙන්න (`192.168.1.50` වෙනුවට ඔයාගේ CyberMax IP එක යොදන්න; Default password: `wirenboard`):
   ```bash
   scp -r "dawasa 1" root@192.168.1.50:/root/cityfarm
   ```
2. දැන් SSH හරහා CyberMax එකට ඇතුළු වී Install කරන්න:
   ```bash
   ssh root@192.168.1.50
   ```
3. CyberMax Terminal එකේ මේ Command ටික පිළිවෙලට Run කරන්න:
   ```bash
   cd /root/cityfarm
   pip3 install -r requirements.txt
   cp cityfarm.service /etc/systemd/system/
   systemctl daemon-reload
   systemctl enable --now cityfarm
   ```
4. *පරීක්ෂාව:* `systemctl status cityfarm` ගැසූ විට කොළ පාටින් **`active (running)`** පෙන්විය යුතුය. Router එකට සම්බන්ධ ෆෝන් එකකින් **`http://192.168.1.50:5000`** විවෘත කළ විට Web Dashboard එක Load වී, Nextion 7" තිරයේ රතු Alarm එක මැකී සජීවී සෙන්සර් අගයන් පෙන්විය යුතුය.

### පියවර 4: ඇත්ත RS-485 රිලේ සහ සෙන්සර් (MQTT Topics) සම්බන්ධ කිරීම
1. Browser එකෙන් Wiren Board ප්‍රධාන පිටුව (`http://192.168.1.50`) විවෘත කර **Devices** ටැබ් එකට යන්න.
2. එහි පෙන්වන රිලේ මොඩියුල සහ සෙන්සර් වල නම් (උදා: `wb-mr6c_11` හෝ `wb-msw-v4_21`) බලාගන්න.
3. CyberMax SSH එකේ `nano /root/cityfarm/app.py` විවෘත කර `MQTT_RELAY_TOPICS` සහ `MQTT_SENSOR_TOPICS` යටතේ ඇති Device IDs ඔබේ සැබෑ උපාංග නම් වලට ගළපා Save (`Ctrl+O`, Enter, `Ctrl+X`) කරන්න.
4. පද්ධතිය Restart කරන්න:
   ```bash
   systemctl restart cityfarm
   ```

### පියවර 5: අන්තර්ජාලයෙන් දුරස්ථව පෙන්වීම (Optional — Cloudflare Tunnel)
විභාගයේදී වෙනත් ජාලයකින් (4G/5G) පෙන්වීමට අවශ්‍ය නම්, CyberMax එකේ හෝ ලැප්ටොප් එකේ Cloudflare Tunnel Run කර Public HTTPS Link එකක් ගන්න:
```bash
cloudflared tunnel --url http://192.168.1.50:5000
```

---

## 4. උපාංග නැතිව ලැප්ටොප් එකෙන් පෙර පුහුණු වන හැටි (Offline Test)
1. `backup/dawasa 1` ෆෝල්ඩරයේ CMD Open කරන්න.
2. `python app.py` ගහලා Enter ඔබන්න.
3. Browser එකේ **`http://localhost:5000`** Open කරන්න → Web Dashboard එක, Simulation බට්න්, Auto-Mix චක්‍රය, සහ CSV/XLSX Journal Export පරීක්ෂා කරන්න.
4. **`http://localhost:5000/api/economics`** වෙත ගොස් Module D Excel ෆයිල් එක Download වෙනවද බලන්න.

---

## 5. ප්‍රධාන දෝෂ නිරාකරණ (Troubleshooting)

| ගැටළුව / Error එක | හේතුව | විසඳුම |
| :--- | :--- | :--- |
| **Nextion එකේ `Model does not match`** | වැරදි මාදිලියක `.tft` එකක් දාලා. | `dawasa 2` හි ඇති අලුත් 7-inch (`NX8048P070_011`) `.tft` එක පමණක් FAT32 SD කාඩ් එකට දමන්න. |
| **Nextion තිරය ගැහෙනවා / Restart වෙනවා** | Power මදි (5V 1A ට අඩුයි). | වෙනම **DC 5V / 2A** ඇඩැප්ටරයකින් Nextion එකට Power දෙන්න. |
| **Nextion එකේ `ПОТЕРЯ СВЯЗИ...` වැටිලා තියෙනවා** | `TX`/`RX` මාරු වෙලා හෝ USB පෝට් එක වෙනස්. | `TX ↔ RX` මාරු කර බලන්න. SSH එකේ `ls /dev/ttyUSB*` ගසා `/dev/ttyUSB0` ද `ttyUSB1` ද බලා `app.py` හි යොදන්න. |
| **Web UI එක ෆෝන් එකෙන් Load වෙන්නේ නෑ** | ෆෝන් එක වෙන Wi-Fi එකක හෝ `cityfarm` නැවතිලා. | ෆෝන් එක CyberMax ගහපු Router එකේම Wi-Fi එකට Connect කරන්න. SSH එකේ `systemctl restart cityfarm` ගසන්න. |
| **Web UI එකේ රිලේ එබුවට ඇත්ත රිලේ ON වෙන්නෑ** | `MQTT_RELAY_TOPICS` වල Device ID වැරදියි. | `http://<CyberMax-IP>` හි Devices ටැබ් එකෙන් නිවැරදි Topic නම බලා `app.py` යාවත්කාලීන කරන්න. |

---

## 6. මොඩියුල් D — කටපාඩම් තියාගත යුතු ප්‍රධාන ආර්ථික ඉලක්කම්

| කරුණ | අගය |
| :--- | :--- |
| මුළු ගොවිපළ ඉඩ | $200\text{ m}^2$ (ප්‍රයෝජනවත් ඉඩ $45\% = 90\text{ m}^2$) |
| රාක්ක ගණන (තට්ටු 3 බැගින්) | **රාක්ක 75** ($2\text{ m} \times 0.6\text{ m}$) |
| LED ලයිට් ගණන | **ලයිට් 900** ($35\text{ W}$ බැගින්, දිනකට පැය 16) |
| මුළු පැළ ධාරිතාව | **පැළ 13,050** |
| මාසික අලෙවි කළ හැකි අස්වැන්න | **පැළ 10,626 / මාසයට** (දින 35 චක්‍රය, $5\%$ අපතේ යාම අඩු කර) |
| **මූලික ආයෝජනය (CAPEX)** | **5,450,000 RUB** |
| **මාසික වියදම (OPEX)** | **877,031 RUB / මාසයට** |
| **පැළ 1ක නිෂ්පාදන වියදම** | **82.54 RUB** |
| **පැළ 1ක විකුණුම් මිල ($10\%$ VAT සමඟ)** | **129.83 RUB** (VAT නැතුව 118.03 RUB) |
| **මාසික ශුද්ධ ලාභය ($25\%$ බදු පසු)** | **282,845 RUB / මාසයට** |
| **ආයෝජනය ආපසු ලැබෙන කාලය (Payback)** | **මාස 19.27** (**20වෙනි මාසයේ සිට ශුද්ධ ලාභයට**) |

---

## 7. විනිශ්චයකරුවන් ඉදිරියේ පෙන්වන පිළිවෙල (5-Minute Demo) & Q&A

1. **මිනිත්තු 1 (Hardware & CyberMax):** Agroaspect CyberMax (Wiren Board 7 Linux) කන්ට්‍රෝලර් එක Router එකට සම්බන්ධ කර, MQTT මගින් RS-485 රිලේ/සෙන්සර් සහ `systemd` Auto-start මගින් අඛණ්ඩව ක්‍රියාත්මක වන බව පැහැදිලි කරන්න.
2. **මිනිත්තු 2 (Web UI):** ෆෝන් එකෙන් `http://<IP>:5000` පෙන්වා, ද්විත්ව පොම්ප ආරක්ෂාව (Low Level / Sensor Fault), Auto-Mix තත්පර 30 විරාමය, සහ CSV/XLSX ලොග් Export පෙන්වන්න.
3. **මිනිත්තු 3 (Nextion 7" HMI):** `page0` (සෙන්සර් + QR කේතය), `page1` (Modes), `page2` (සති 4 Tech Card W1–W4), `page3` (රිලේ 10) ඔබා Web UI සමඟ සජීවීව Update වන හැටි සහ `tm_watchdog` ආරක්ෂාව පෙන්වන්න.
4. **මිනිත්තු 4–5 (Module D Excel):** ශීට් 3 සහ 4 පෙන්වා **CAPEX 5.45M RUB, මාසික ලාභය 282,845 RUB, සහ මාස 19.27 Payback** ප්‍රතිඵලය පැහැදිලි කරන්න.

### විභාග ප්‍රශ්න-පිළිතුරු (රුසියානු / සිංහල)
* **Q1:** *Зачем пауза 30 секунд между удобрениями A и B?*
  * **A:** «Чтобы концентрированные растворы A и B не вступили в реакцию и не выпали в осадок. За 30 секунд раствор A полностью перемешивается.» *(සාන්ද්‍ර A සහ B පොහොර ගැටී අවක්ෂේප හැදෙන එක වැළැක්වීමට.)*
* **Q2:** *Как работает защита насоса от сухого хода?*
  * **A:** «Двойная защита: при низком уровне воды или отказе датчика уровня контроллер мгновенно отключает насос и выводит аварию на Web и Nextion.» *(වතුර අඩු වුණත් සෙන්සරය කැඩුණත් පොම්පය එවෙලෙම නවතී.)*
* **Q3:** *Какой срок окупаемости проекта?*
  * **A:** «19,27 месяца при инвестициях 5,45 млн руб. и чистой прибыли 282 845 руб./мес. С 20-го месяца ферма выходит в плюс.» *(මාස 19.27කින් ආයෝජනය ආපසු ලැබී 20වෙනි මාසයේ සිට ශුද්ධ ලාභ ලබයි.)*

**🏆 තරගයට සුබ පැතුම්!**