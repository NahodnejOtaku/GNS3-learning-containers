[![ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/D2A32CKYI4)

[English](README.md) | [Čeština](README.cs.md)

# GNS3-learning-containers

Sada Docker obrazů pro GNS3, se kterými lze stavět síťové topologie a učit se
na nich adresaci, směrování, firewall, DNS, DHCP a další síťové služby.
Kontejnery představují počítače a routery v simulované síti; jejich rozhraní
propojujete v projektu GNS3 a jejich konfiguraci provádíte uvnitř kontejnerů.

Tyto kontejnery se používají také v předpřipravené studentské VM popsané
v repozitáři [NahodnejOtaku/GNS3-learning-VM](https://github.com/NahodnejOtaku/GNS3-learning-VM).
VM je založená na Debianu 13 s prostředím XFCE a obsahuje GNS3 a VS Code.
V GNS3 jsou připravené MikroTik CHR, šablony pro linuxové klientské, serverové
a routerové kontejnery z tohoto repozitáře a uzel Internet pro simulaci
poskytovatelů připojení. Repozitář VM popisuje také skript pro nastavení této
simulace ISP.

## Který obraz použít

| Obraz | Role v topologii | Co v něm můžete dělat |
| --- | --- | --- |
| `network-base` | Univerzální síťový počítač nebo diagnostická stanice. | Zjišťovat adresy a trasy, testovat dosažitelnost, zachytávat provoz a ručně nastavovat firewall. Obsahuje desktopové prostředí, terminál, Wireshark, tcpdump, ping, traceroute, mtr, nmap, dig/nslookup, netcat, curl/wget, SSH klienta, OpenVPN a Python se Scapy. Nemá Firefox. |
| `network-client` | Klientská stanice, ze které uživatel přistupuje k ostatním zařízením. | Otevírat webové stránky přes Firefox ESR, připojovat se k FTP přes FileZillu nebo používat příkazové síťové nástroje ze `network-base`. Domovská stránka Firefoxu je prázdná a jeho telemetrie a studie jsou vypnuté. |
| `network-router` | Směrovač mezi jednou či více podsítěmi. | Nastavovat adresy rozhraní, propojit segmenty a konfigurovat statické či dynamické směrování, NAT, firewall a DHCP/DNS. Obsahuje FRR, WireGuard, dnsmasq, nftables a diagnostické nástroje. |
| `network-server` | Počítač poskytující služby klientům. | Pro laboratorní úlohy konfigurovat například SSH, DNS (BIND), DHCP, web (nginx), FTP (vsftpd), e-mail (Postfix), sdílení souborů (Samba/NFS) nebo certifikáty (Easy-RSA). Obraz obsahuje potřebné programy; jejich konfiguraci a spuštění proveďte podle zadání úlohy. |

`network-client`, `network-router` a `network-server` jsou odvozené od
`network-base`, takže mají také jeho desktop a diagnostické nástroje. Serverové
programy nejsou přednastavenými hotovými službami: samotná instalace obrazu
nenahrazuje konfiguraci DNS zón, DHCP rozsahů, webových stránek ani účtů.

## Síťová konfigurace

V obrazech `network-base`, `network-client` a `network-server` otevřete z menu
desktopu **Network Settings**. Vyberte rozhraní a nastavte IPv4 či IPv6
nezávisle: automaticky (DHCP, u IPv6 také SLAAC/DHCPv6) nebo staticky. Změny
potvrďte tlačítkem **Apply** pro příslušnou adresní rodinu. Konfigurace se
ukládá a při startu kontejneru se obnovuje. Tato aplikace nastavuje síťové
rozhraní; sama nezajišťuje směrování mezi podsítěmi ani neposkytuje DHCP
ostatním zařízením.

Router nabízí aplikaci **Router Settings**, která se při startu routerového
obrazu otevře automaticky. Její části slouží k těmto úkonům:

- **Interfaces & IP** – přidávání a odebírání adres IPv4/IPv6 a zapínání či
  vypínání rozhraní.
- **Network settings** – automatická nebo statická konfigurace IP adres,
  výchozí brány a DNS pro vybrané rozhraní.
- **Bridges** – vytvoření linuxového bridge a připojení rozhraní.
- **Routing (Static & FRR)** – přidávání statických tras nebo práce s FRR pro
  dynamické směrování; jsou připravené ukázkové šablony pro OSPF, RIP a RIPng.
- **NAT** – pravidla SNAT/masquerade a DNAT.
- **Firewall** – stavový firewall nftables, pravidla povoleného provozu a
  přehled pravidel a aktivních spojení.
- **DHCP & DNS (dnsmasq)** – nastavení DHCP rozsahu, upstream DNS a lokálních
  DNS záznamů či přeposílání dotazů.
- **Terminal**, **Files** a **Wireshark** – terminál, prohlížení souborů a
  zachytávání paketů přímo na routeru.

V routerovém obrazu je při startu povoleno IP forwarding, tedy předávání paketů
mezi rozhraními. To samo o sobě nezaručuje průchod mezi sítěmi: stále je třeba
nastavit adresy a trasy a případně upravit firewall nebo NAT.

## Pozorování provozu a firewall

V terminálu lze pro rychlé zachycení paketů na `eth0` použít připravené Bash
aliasy:

```sh
capture          # veškerý provoz
capture-dns      # DNS
capture-dhcp     # DHCP
capture-http     # HTTP
capture-https    # HTTPS
capture-ospf     # OSPF
```

Alias spustí tcpdump a zobrazuje pakety v terminálu; ukončíte jej pomocí
`Ctrl+C`. Pro jiné rozhraní nebo podrobnější filtry použijte přímo `tcpdump`
nebo grafický Wireshark.

Firewall je při startu všech kontejnerů vypnutý. V základním obrazu jej lze
ovládat příkazem `lab`:

```sh
lab firewall enable   # načte výchozí pravidla nftables
lab firewall status   # vypíše aktuální pravidla
lab firewall reset    # smaže pravidla a načte výchozí sadu
lab firewall disable  # smaže pravidla
```

Výchozí pravidla povolují odchozí provoz a stavová navázaná spojení; nový
příchozí provoz a přeposílání jsou jinak blokovány. Povolují také SSH, porty
VNC 5900–5999, odpovědi DHCP a odpovědi DNS. Router má navíc firewall
konfigurovatelný z aplikace **Router Settings**. Příkaz `lab-network-reset`
odstraní konfiguraci rozhraní `eth0` a uvolní jeho DHCP pronájem.

## Sestavení obrazů

Pro sestavení je potřeba Docker. V kořenovém adresáři repozitáře sestavte
nejprve základ a potom obrazy, které chcete v GNS3 použít:

```sh
docker build -t network-base ./network-base
docker build -t network-client ./network-client
docker build -t network-router ./network-router
docker build -t network-server ./network-server
```

V GNS3 vytvořte Docker kontejnery s odpovídajícími názvy obrazů. Konkrétní
topologii, rozhraní a jejich propojení nastavte v projektu GNS3. Pokud změníte
`network-base`, sestavte znovu i všechny obrazy, které jsou z něj odvozené.

## Zachování souborů

Adresář `/root` je deklarován jako Docker svazek; soubory uživatele a uložená
síťová nastavení proto mohou přetrvat mezi spuštěními podle toho, jak GNS3
svazky pro kontejner nastaví. Firefox cache se při startu čistí. Příkazy
firewallu a síťové konfigurace mění stav uvnitř kontejneru, proto po restartu
ověřte, zda se dané nastavení obnovilo.

## Licence

Projekt je dostupný pod licencí [MIT](LICENSE). Při distribuci nebo vytváření
odvozených děl ponechte oznámení o autorských právech a text licence a uveďte
zdroj: <https://github.com/NahodnejOtaku/GNS3-learning-containers>.
