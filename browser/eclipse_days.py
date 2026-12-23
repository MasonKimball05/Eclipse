# A solar eclipse for every day of the year, and where it was seen: the day you started with Eclipse (Settings, your card)
# was one's too.
#
# From NASA's catalog (CREDIT). Of all there've been on a date, the one kept has an article in Wikipedia if any does, was
# total if one was, and is the latest. The others have NASA's map of where it was seen. February 29 has had none since
# 1188. Dates are those of the calendar then in use (Julian, before October 15, 1582), by the time at Greenwich.
#
# Where: along its path, west to east, by today's names, from Wikipedia's lists of each century's (or, for a partial one,
# all it was seen from). With a ~, it's only where it was at its fullest, from the catalog's coordinates: no list says
# more, or its path was all at sea.

from datetime import date, datetime, timedelta, timezone
from typing import NamedTuple

CREDIT = "Eclipse Predictions by Fred Espenak and Jean Meeus (NASA's GSFC)"  # (as NASA asks)
KINDS = {"T": "total", "A": "annular", "H": "hybrid", "P": "partial"}
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
          "December")
# [a month's days, a line each: the year, which kind it was (a small letter: it has no article), and where]
DAYS = [
    """
1889T from Alaska's Aleutian Islands to Canada
1508a ~Quebec
1908T from the central Pacific to Costa Rica
1992A from Micronesia to California
1954A in Antarctica
2019P in northeast Asia and Alaska
1209t ~the Southern Ocean
1750h ~southern Egypt
1777a ~the Atlantic
1815a in the Antarctic Peninsula
1880t from the Marshall Islands to Wyoming
1442a ~the ocean south of Africa
1526a ~the Sea of Okhotsk
1926T from central Africa to the Philippines
2010A from central Africa to China
1972A in Antarctica
1703h ~the coast of Antarctica
1749t ~the South Pacific
1768h ~northern Mexico
1833a in Chile and Argentina
1814a from Peru to central Africa
1898T from Nigeria to China
1917P in Europe, northeast Africa and Asia
1925T from Minnesota to Massachusetts
1944T from Peru to West Africa
2009A in Indonesia and Borneo
1721t ~the Southern Ocean
1702a ~the Coral Sea
1245t ~the South Atlantic
1786h ~the sea near Okinawa
1348a ~the southern Indian Ocean
""",
    """
1897a in Colombia, Venezuela and Trinidad and Tobago
1878a in Antarctica and Australia
1916T from Colombia to Guadeloupe
1943T from China to Alaska and the Yukon
1962T from Indonesia to the Solomon Islands
1655a ~the middle of the Atlantic
2008A in Antarctica
1739t ~the Southern Ocean
1766T ~the ocean south of Africa
1366a ~the South Atlantic
1804h from Mauritania to Russia
1850a from Angola to the Philippines
1896a in Antarctica
1934T from Indonesia to Micronesia
1961T from France to the Soviet Union
1980T from Angola to China
1692a ~western China
1757t ~the South Atlantic
1719a ~western Pakistan
1784t ~the South Pacific
1803t from French Polynesia to the Bahamas
1887a in Chile
1906P in Antarctica and southern Australia
1933A from Chile to Arabia
1952T from central Africa to the Soviet Union
1998T from the Galápagos to the Caribbean
1142a ~the Southern Ocean
1710a ~the North Atlantic
1188a ~the sea off Papua New Guinea
""",
    """
1775t ~the South Pacific
1718p ~the Norwegian Sea
1337a ~Egypt's Sinai
1802T from Antarctica to Vanuatu
1924P in southern Africa and Antarctica
1905A from Australia to Vanuatu
1970T from Mexico to eastern Canada
1644t ~the Pacific off Peru
2016T from Indonesia to the Marshall Islands
1728a ~the North Pacific
1709a ~the Gulf of Guinea
1793t ~the southern Indian Ocean
1812p ~the coast of Antarctica
1820t from Antarctica to Madagascar
1839t from Chile to Egypt
1942P in Antarctica and the South Pacific
1923A from Chile to Madagascar
1988T in Indonesia and the Philippines
2007P in Asia, Alaska and northeastern Europe
2015T in the Faroe Islands and Svalbard
1224a ~the western Amazon
1792a ~the Pacific off Central America
1773a ~Kazakhstan
1811t from Chile to Mozambique
1857T from Australia to Mexico
1484t ~the South Pacific
1941A in Peru, Bolivia and Brazil
1922A from Peru to Kuwait
2006T from Brazil to Kazakhstan
1680t ~the Democratic Republic of the Congo
1699h ~the southern Indian Ocean
""",
    """
1764a ~the Bay of Biscay
1745a ~the Pacific near Palau
1829t ~the South Pacific
1810a in Indonesia
1856t in Antarctica and Australia
1875T from Myanmar to China
1940A from Kiribati to South Carolina
2005H from the South Pacific to Venezuela
1986P in Australia, New Zealand and Antarctica
1698t ~the Pacific south of Mexico
1717h ~the South Atlantic
1782a ~Montana and Wyoming
1801P ~Scandinavia
1828h from Equatorial Guinea to China
1847t in Australia
1893T from Chile to Sudan
1912H from Venezuela to Russia
1977A from Namibia to Seychelles
1958A from the Maldives to Japan
2023H from Western Australia to Indonesia
1697t ~the Russian Far East
1716t ~the Pacific near Guam
1735h ~the Pacific near New Zealand
1800a ~the Kuril Islands
1865T from Chile to Mozambique
1892t in Antarctica
1511t ~the South Atlantic
1930H from California to Newfoundland
2014A in Antarctica
1957A in the Soviet Union and the Arctic
""",
    """
1166t ~Guinea
1212t ~the Arctic Ocean
1715T ~Sweden
1780a ~the South Atlantic
1818a from Benin to Kazakhstan
1883T in the Cook Islands
1902P in the eastern South Pacific
1510h ~the western Pacific
1929T from Indonesia to the Philippines
2013A from Australia to Kiribati
1975P in Europe, North Africa and the Arctic
1706T ~western Poland
1752t ~the Gulf of Mexico
1771h ~eastern Brazil
1836a from Central America to Kazakhstan
1817a from South Africa to the Philippines
1882T from Burkina Faso to China
1901T from Madagascar to New Guinea
1928T ~the Southern Ocean
1947T from Chile to Kenya
1993P in North America and northern Europe
1724T ~Ontario
1221t ~Mongolia
1789h ~the South Pacific
1770t ~the Pacific east of Japan
1854A from the Marshall Islands to Maine
1835a from Chile to Kenya
1900T from Mexico to Egypt
1938T in the islands of the far South Atlantic
1965T from New Zealand to Peru
2003A from Greenland to Scotland
""",
    """
2011P from northeast Asia to Iceland
1704a ~the South Atlantic
1742t ~the Pacific off Kamchatka
1788t ~northern Iraq
1369h ~the coast of China
1807h in Indonesia and Australia
1453t ~the Indian Ocean
1956T ~the South Pacific
1592t ~the Pacific near Easter Island
2021A from Ontario to the Russian Far East
1983T from Indonesia to Vanuatu
1211t ~the South Atlantic
1760t ~the Caspian shore of Kazakhstan
1341a ~the South Pacific
1787t ~the Arctic coast of Russia
1806T from Mexico to New England and West Africa
1909H from Russia to Greenland
1871a from Indonesia to the Cook Islands
1936T from Greece to Japan
1974T in Western Australia
2001T from Angola to Madagascar
1713a ~the central Pacific
1675a ~the Arctic Ocean
1778T ~the Atlantic south of Newfoundland
1340a ~the Pacific off Mexico
1824T from China to Japan
1843h in Peru, Bolivia and Paraguay
1908A from Mexico to Ghana
1927T from the United Kingdom to Alaska's Aleutian Islands
1992T in Uruguay and Brazil
""",
    """
2011P in the ocean off Antarctica
2019T from the South Pacific to Argentina
1712a ~the North Pacific
1796t ~the North Pacific
1777t ~the central Pacific
1815t in Russia and northern Canada
1880a in the Falkland Islands
1842T from Portugal to China
1945T from Oregon to Central Asia
1972T from the Soviet Union to eastern Canada
2010T from Polynesia to Argentina
1684h ~the North Atlantic
2018P in southern Australia and Antarctica
1768h ~the ocean south of Australia
1730a ~the Mongolian steppe
1795t ~the Indian Ocean
1833t in Iceland and the Russian Far East
1860T from Oregon to Eritrea
1879a from Guinea to Somalia
1963T from Japan to Maine
1906P in Argentina and Chile
2009T from India to Japan's Ryukyu Islands
1153t ~the southern Indian Ocean
1702h ~the North Pacific
1786t ~the ocean off South Africa
1348h ~the Gulf of Alaska
1832t from Mexico to Tanzania
1851T from Alaska to Azerbaijan
1878T from Alaska to the Caribbean
1916A in Australia
1981T in the Soviet Union
""",
    """
2008T from northern Canada to China
1674t ~the ocean south of Australia
1236a ~eastern Finland
1701t ~southern Tanzania
1804t in Chile and Argentina
1328t ~the southern Indian Ocean
1869T from the Russian Far East to North Carolina
1496t ~the Pacific off California
1896T from Norway to Japan
1980A from Kiribati to Brazil
1999T from the United Kingdom to India
1942P in Antarctica
1189h ~the South Pacific
1757a ~the Canadian Arctic
1719t ~the Pacific off Peru
1822t in Australia and New Caledonia
1803A from Western Sahara to Yemen
1868T from Ethiopia to Papua New Guinea
1887T from Germany to Japan
1952A from Peru to Uruguay
2017T from Oregon to South Carolina
1998A from Indonesia to Vanuatu
1691t ~Colombia
1710t ~the South Pacific
1756a ~the Pacific coast of Mexico
1737t ~the Pacific near New Caledonia
1840t from Angola to Madagascar
1802A from Greenland to China
1886T from Panama to Madagascar
1905T from Canada to Oman
1932T from northern Canada to Massachusetts
""",
    """
2016A from Gabon to Madagascar
1997P in Australia, the South Pacific and Antarctica
1690t ~the North Pacific
1728t ~South Australia
1793a ~eastern Poland
1755t ~the ocean south of Madagascar
1858T in Peru, Bolivia and Brazil
1885T in New Zealand and Antarctica
1904T from New Guinea to Chile
1923T from the Kuril Islands to Belize
1988A from Somalia to Macquarie Island
1950T from the Soviet Union to Alaska's Aleutian Islands
2015P in southern Africa and Antarctica
1708t ~Central Asia
1746t ~the coast of South Africa
1773t ~the Pacific off Chile
1876t in Niue
1857a from Turkey to Australia
1522a ~the ocean south of Tasmania
1960P in North America and eastern Siberia
1941T from the Soviet Union to Micronesia
1968T from the Soviet Union to China
1987A from the Soviet Union to Samoa
1158a ~the ocean south of Africa
1764t ~the South Pacific
1326a ~Hawaii
1791t ~the ocean near New Zealand
1829a from Russia to Hawaii
1894t from the Congo to Seychelles
1913P in southern Africa and Antarctica
""",
    """
1940T from Colombia to South Africa
1959T from Massachusetts to Somalia
1986H ~the North Atlantic
1717h ~the Carolinas
1214t ~the Taiwan Strait
1744t ~the North Pacific
1801P ~the Southern Ocean
1306a ~the Antarctic Peninsula
1809t in Antarctica
1912T from Ecuador to Brazil
1931P in South America and Antarctica
1977T in Colombia and Venezuela
1670a ~the ocean south of Tasmania
2023A from Oregon to Brazil
1716a ~southern Africa
1735h ~the Pacific off Japan
1781t ~the Indian Ocean off East Africa
1800t ~the ocean south of Africa
1865A from Washington state to Mali
1827h in Antarctica
1930T from Tonga to Argentina
1911A from Russia to the Solomon Islands
1976T from Tanzania to Australia
1995T from Iran to Indonesia
2022P in Europe, Asia and northeast Africa
1753h ~southern Egypt
1780T ~the western Atlantic
1799t ~the coast of Peru
1818t ~the South Pacific
1845h in Antarctica
1902P in Europe and Asia
""",
    """
1948T from the Congo to Mauritius
1967T ~the ocean off Antarctica
2013H from Gabon to Ethiopia
1668h ~the Sahara
1706a ~the ocean off Cape Horn
1771h ~southern Mexico
1714p ~the coast of Antarctica
1798t ~the North Pacific
1836t in Australia
1920P in North America, western Europe and northwest Africa
1901A from Sicily to the Philippines
1985T in Antarctica
2012T in northern Australia
1659t ~the North Atlantic
1724a ~the Southern Ocean
1705a ~the South Atlantic
1789h ~the Philippine Sea
1751a ~Antarctica
1816T from Norway to western China
1854h in Brazil
1938P from northeast Asia to western North America
1984T in Indonesia and Papua New Guinea
2003T in Antarctica
1677t ~the Pacific near Hawaii
2011P in Antarctica, South Africa and New Zealand
1220a ~the South Pacific
1788a ~the South Pacific
1769a ~Antarctica
1807h from Mauritania to Iran
1853T in Peru, Bolivia and Brazil
""",
    """
1480h ~the Pacific
1937A from Japan to Kiribati
1918A from Chile to Angola
2021T in Antarctica
1676t ~the Indian Ocean near Mauritius
1695t ~southern Pakistan
1760a ~the Weddell Sea, off Antarctica
1741a ~the Indian Ocean
1825h in Mexico and Florida
1806a in Australia and Tonga
1852t from Russia to Japan
1871T from India to Kiribati
1936A from Australia to the Pitcairn Islands
2020T in Chile and Argentina
1982P in Europe, the Middle East and Asia
1694t ~northern Chile
1713h ~the Atlantic north of Puerto Rico
1778a ~the Southern Ocean
1759a ~the South Atlantic
1824a from Brazil to Madagascar
1843t from Saudi Arabia to the Philippines
1889T from Venezuela to Somalia
1908H from Chile to Brazil
1973A from Mexico to Algeria
1954A from Namibia to Indonesia
2019A from Saudi Arabia to Guam
1693t ~the Southern Ocean
1712t ~the Coral Sea
1731h ~the western Pacific
1758a ~western India
1861t from Venezuela to Greece
""",
]
# Every one there is while you could be starting: yours may be the very day (they all have articles). With when it's at
# its fullest, in UTC: the Eclipse Moon (moon_native.py) counts down to the next
SEEN = """
20240408T1817 from Mexico to eastern Canada
20241002A1845 from Easter Island to Argentina
20250329P1047 from eastern Canada to Europe
20250921P1942 in New Zealand, the South Pacific and Antarctica
20260217A1212 in Antarctica
20260812T1746 from Greenland to Spain
20270206A1600 in Chile and Argentina
20270802T1007 from Morocco to Somalia
20280126A1508 from Ecuador to Spain
20280722T0255 in Australia and New Zealand
20290114P1713 in North and Central America
20290612P0405 from northern Europe to Alaska
20290711P1536 in Chile and Argentina
20291205P1503 in Antarctica and the tip of South America
20300601A0628 from Algeria to Japan
20301125T0650 from Namibia to Australia
20310521A0715 from Angola to Indonesia
20311114H2106 from the Pacific to Panama
20320509A1325 ~the South Atlantic
20321103P0533 in Asia and eastern Europe
20330330T1801 in the Russian Far East and Alaska
20330923P1353 in South America and Antarctica
20340320T1017 from Nigeria to China
20340912A1618 from Chile to Brazil
20350309A2305 in New Zealand
20350902T0155 from China to Japan
20360227P0445 in Antarctica, Australia and New Zealand
20360723P1031 in Antarctica
20360821P1724 from the Russian Far East to western Europe
20370116P0948 in Europe, North Africa and the Middle East
20370713T0239 in Australia and New Zealand
20380105A1346 from Cuba to Egypt
20380702A1332 from Colombia to Somalia
20381226T0059 in Australia and New Zealand
20390621A1712 from Alaska to Belarus
20391215T1622 in Antarctica
20400511P0342 in Australia, New Zealand and Antarctica
20401104P1908 in North and Central America
20410430T1151 from Angola to Somalia
20411025A0135 from Mongolia to Kiribati
20420420T0216 from Indonesia to the Philippines
20421014A0159 from Thailand to New Zealand
20430409T1856 in the Russian Far East
20431003A0300 ~the Southern Ocean
20440228A2023 ~the ocean off Antarctica
20440823T0116 from Greenland to South Dakota
20450216A2355 from New Zealand to Kiribati
20450812T1741 from California to Brazil
20460205A2305 from Indonesia to Idaho
20460802T1020 from Brazil to southern Africa
20470126P0132 in East Asia and Alaska
20470623P1051 in the Arctic and northeast Asia
20470722P2235 in Australia and New Zealand
20471216P2349 in Antarctica, Chile and Argentina
20480611A1257 from Colorado to Pakistan
20481205T1534 from Chile to Botswana
20490531A1358 from Peru to Tanzania
20491125H0532 from Saudi Arabia to Micronesia
20500520H2041 ~the South Pacific
20501114P1329 from eastern Canada to Europe and Africa
"""


class Eclipse(NamedTuple):
    year: int
    kind: str   # "total"
    where: str  # "seen from Venezuela to Somalia"
    page: str   # …to read about it


def _link(year, month, day, article) -> str:
    if article:
        return f"https://en.wikipedia.org/wiki/Solar_eclipse_of_{MONTHS[month - 1]}_{day},_{year}"
    first = (year - 1) // 100 * 100 + 1
    return f"https://eclipse.gsfc.nasa.gov/5MCSEmap/{first:04d}-{first + 99:04d}/{year:04d}-{month:02d}-{day:02d}.gif"


def eclipse_on(day: date) -> Eclipse:
    """The eclipse that fell on `day`: that very day if there was one, or else on the same day of another year."""
    today = f"{day:%Y%m%d}"
    line = next((seen[:4] + seen[8] + seen[13:] for seen in SEEN.split("\n") if seen.startswith(today)), None) \
        or DAYS[day.month - 1].strip().split("\n")[day.day - 1]
    year, kind, where = int(line[:4]), line[4], line[6:]
    where = f"at its fullest over {where[1:]}" if where[0] == "~" else f"seen {where}"
    return Eclipse(year, KINDS[kind.upper()], where, _link(year, day.month, day.day, kind.isupper()))


class Coming(NamedTuple):
    at: datetime  # when it's at its fullest
    kind: str
    where: str    # "in Chile and Argentina", "over the South Pacific"
    page: str


def coming() -> list[Coming]:
    """Every one from 2024 to 2050."""
    found = []
    for line in SEEN.strip().split("\n"):
        at = datetime.strptime(line[:8] + line[9:13], "%Y%m%d%H%M").replace(tzinfo=timezone.utc)
        where = line[14:]
        found.append(Coming(at, KINDS[line[8]], f"over {where[1:]}" if where[0] == "~" else where,
                            _link(at.year, at.month, at.day, True)))
    return found


UNDER_WAY = timedelta(minutes=40)  # (either side of its fullest: somewhere it goes on for longer, but the least last this)


def next_eclipse(now: datetime, total=False) -> tuple[datetime | None, Coming | None]:
    """(when the last one was, the next, or the one that's happening), of the total ones only if you like."""
    ones = [one for one in coming() if not total or one.kind in ("total", "hybrid")]
    last = [one.at for one in ones if one.at + UNDER_WAY < now]
    return last[-1] if last else None, next((one for one in ones if one.at + UNDER_WAY >= now), None)
