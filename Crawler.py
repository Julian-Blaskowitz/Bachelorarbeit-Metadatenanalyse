import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse, urlunparse
from collections import defaultdict
import os
import csv
import re
import pandas as pd

# Besuchte Seiten des Crawlers
besuchte_seiten = set()
# Davon besuchte Dateiseiten
besuchte_datei_seiten = set()

# defaultdict wird verwendet da vor Programmbeginn nicht bekannt ist welche Extensions vorhanden sind
# Zähler die Vorkommensanzahl der jeweiligen Extensions
dateiarten_zaehler = defaultdict(int)
# Zählt die Gesamtgröße der jeweiligen Extensions
dateiart_gesamtgroeße = defaultdict(int)
# Zählt die Anzahl der erfolgreich abgelesenen Dateigrößen aus den Headerinformationen
dateiart_erfolgreiche_reads = defaultdict(int)
# Zählt die Anzahl der nicht ablesbaren Dateigrößen aus den Headerinformationen
dateiart_fehlgeschlagene_reads = defaultdict(int)

# Regex Pattern um Extensions zu erkennen. Die Gruppe ab "(" ist die optionale Suche auf Dateiendungen mit zweiten Punkt beispielsweise .tar.gz
dateiart_muster = re.compile(r"\.[a-zA-Z]+(\.[a-zA-Z]+)?$")
session = requests.Session()

# Änderung von https:// in http:// um Duplikate in den Urls zu vermeiden
def normalisiere_url(url):
    if url.startswith("https://"):
        url = "http://" + url[8:]

    # unnötige Elemente am Ende entfernen
    parsed = urlparse(url)
    normalisierte_url = urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
    return normalisierte_url

# Gibt für eine Url die Dateiextension aus
def ermittle_dateiart_von_url(url):
    path = urlparse(url).path
    return os.path.splitext(path)[1].lower()

def ist_dateilink(url):
    # Path ist alles nach .com / .de usw.     
    path = urlparse(url).path
    return bool(dateiart_muster.search(path))

# Untersucht die Headerinformation auf die Dateigröße
def ermittle_datei_groesse(url):
    groesse = None
    try:
        # Headeranfrage mit Wartezeit von 2.50 Sekunden
        response = session.head(url, timeout=2.50)
        # Response-Status-Code 200 = OK
        if response.status_code == 200 and "Content-Length" in response.headers:
            groesse = int(response.headers["Content-Length"])
    except requests.RequestException:
         pass
    return groesse

# Umwandlung der Bytegrößen in andere Einheiten
def formatiere_groesse(byte_groesse):
    if byte_groesse >= 1000000000:
        return str(round(byte_groesse / 1000000000, 2)) + " GB"
    elif byte_groesse >= 1000000:
        return str(round(byte_groesse / 1000000, 2)) + " MB"
    elif byte_groesse >= 1000:
        return str(round(byte_groesse / 1000, 2)) + " KB"
    else:
        return str(byte_groesse) + " B"

# Bilder aus einer Basis-Url wie "http://beispiel.de/" einen Link zur weiterführenden Datei wie http://beispiel.de/bild.jpg
# Beispiel eines Tags mit img und src:    
# <img alt="Uninow" height="1000" src="bild.jpg" width="1000"/>
def ermitte_link_auf_tag(tag, base_url):

    # Passendes Weiterleitungsattribut zum Element bilden
    if tag.name == "a" or tag.name == "link":
        attribut_name = "href"
    elif tag.name == "img" or tag.name == "script":
        attribut_name = "src"
    else:
        return None

    # Überprüfung ob eine richtige Kombination von tag und attribute vorliegt
    if tag.has_attr(attribut_name):
    
    
        # tag: 
        # <img alt="Uninow" height="1000" src="bild.jpg" width="1000"/>
        # raw url:
        # bild.jpg
        raw_url = tag[attribut_name]

        # Base url + raw url = http://beispiel.de/bild.jpg
        return urljoin(base_url, raw_url)
    return None

# Verarbeitet alle besuchten Dateien
def verarbeite_besuchte_dateiurls():
    for url in besuchte_datei_seiten:
        verarbeite_url(url)

# Sucht für alle Links mit Extensions die Größe heraus
def verarbeite_url(datei_url):
    # Gibt zu einer Url die Extension an (.jpg usw)
    dateiart = ermittle_dateiart_von_url(datei_url)
    if not dateiart:
        return

    # defaultdict der Extensions updaten
    dateiarten_zaehler[dateiart] += 1

    # Größe mit Hilfe des Url-Headers ermitteln
    groesse = ermittle_datei_groesse(datei_url)
    if groesse:
        dateiart_gesamtgroeße[dateiart] += groesse
        dateiart_erfolgreiche_reads[dateiart] += 1
    else:
        dateiart_fehlgeschlagene_reads[dateiart] += 1

def crawl(start_url, maximale_anzahl_an_seiten):

    domain = urlparse(start_url).netloc

    # Die Queue beginnt mit der Start-Url und wird im laufe der Funktion aufgebaut und abgearbeitet
    queue = [start_url]

    while queue:
        if len(besuchte_seiten) >= maximale_anzahl_an_seiten:
            # Abbruch nach erreichter maximaler Anzahl an Seiten, wurde zum testen verwendet
            break

        # Logik die ausgeführt wird solange noch Links zu crawlen sind

        # Erstes Element der Queue entfernen und Url normalisieren
        url = queue.pop(0)

        print("Aktuelle Webseite: " + url)
        normalisierte_url = normalisiere_url(url)

        if normalisierte_url in besuchte_seiten:
            # Keine Bearbeitung falls der Link schon einmal vorkam
            continue

        besuchte_seiten.add(normalisierte_url)

        try:
            response = session.get(normalisierte_url, timeout=2.50)
            if not response.ok or "text/html" not in response.headers.get("Content-Type", ""):
                # Abbruch bei serverseitigen Fehler oder wenn es keine HTML-Seite ist
                continue
        except Exception:
            # Abbruch bei sonstigen Fehlern
            continue

        # Umwandlung des HTML-Strings in ein durchsuchbares Objekt
        soup = BeautifulSoup(response.text, "html.parser")

        # anchor, image, script und link im HTML-Object suchen in Kombination mit einem Weiterletigungselement wie href oder src
        a_tags = soup.find_all("a", href=True)
        img_tags = soup.find_all("img", src=True)
        script_tags = soup.find_all("script", src=True)
        link_tags = soup.find_all("link", href=True)
        # Beispiel eines Tags mit img und src:
        # <img alt="Uninow" height="1000" src="/_assets/38123625d6ff1081e43f6e173c03280e/Images/Pagelayout/socialbar/uninow.png" width="1000"/>
        file_tags = a_tags + img_tags + script_tags + link_tags
        for tag in file_tags:

            # Weiteführenden Link aus der Kombination bilden
            url = normalisiere_url(ermitte_link_auf_tag(tag, normalisierte_url))
            if url:
                domain_of_url = urlparse(url).netloc
                if url not in besuchte_datei_seiten and domain_of_url == domain and ist_dateilink(url):
                    besuchte_datei_seiten.add(url)

        # Crawlerqueue erweitern. Bei Seiten auf die mit a und href weitergeleitet wird handelt es sich um Seiten welche weitere Links beinhalten
        # welche im Gegensatz zu den anderen 3 Kombinationen keine Endpunkte darstellen
        for link_tag in a_tags:
            href = link_tag["href"]
            # Volle Url auf Basis der Baseurl und des href erstellen
            url = normalisiere_url(urljoin(normalisierte_url, href))
            domain_of_url = urlparse(url).netloc
            if url not in besuchte_seiten and url not in besuchte_seiten:
                # Falls der Link noch nicht besucht wurde wird er der Queue hinzugefügt
                queue.append(url)


if __name__ == "__main__":
    start_url = "https://www.w-hs.de"
    ausgabeordner = r"C:\Users\julian\Desktop\Bachelorarbeit\WHS_Statistiken"

    # max_pages kann zum testen verwendet werden
    crawl(start_url, maximale_anzahl_an_seiten=99999999)
    verarbeite_besuchte_dateiurls()

    daten_zeilen = []
    for dateiart, zaehler in dateiarten_zaehler.items():
        # Loopt über jede Extension mit Angabe der Extension und Anzahl der Vorkommen

        # Gesamtgröße der jeweiligen Extension
        gesamtgroesse = dateiart_gesamtgroeße.get(dateiart, 0)
        # Gesamtanzahl der erfolgreich abgelesenen Dateigrößen aus den Headern für die jeweilige Extension
        reads = dateiart_erfolgreiche_reads.get(dateiart, 0)
        # Gesamtanzahl der fehlgeschlagenen abgelesenen Dateigrößen aus den Headern für die jeweilige Extension
        fails = dateiart_fehlgeschlagene_reads.get(dateiart, 0)
        
        # Durchschnittliche Dateigröße der jeweiligen Extension bestimmen
        if reads > 0:
            durchschnittsgroesse = gesamtgroesse / reads
        else: 
            durchschnittsgroesse = 0

        daten_zeilen.append({
            "Dateiformat": dateiart,
            "Anzahl erfolgreich": reads,
            "Anzahl fehlgeschlagen": fails,
            "Anzahl gesamt": zaehler,
            "Durchschnittliche Größe": formatiere_groesse(durchschnittsgroesse),
            "Gesamtgröße": formatiere_groesse(gesamtgroesse)
        })

    dataframe = pd.DataFrame(daten_zeilen)
    dataframe.sort_values(by="Gesamtgröße", ascending=False, inplace=True)

    # Speichern der Statistiken als Excel-Datei
    ausgabe_excel_datei = os.path.join(ausgabeordner, "datei_statistiken.xlsx")
    dataframe.to_excel(ausgabe_excel_datei, index=False)
    try:
        dataframe.to_excel(ausgabe_excel_datei, index=False)
        print("Speicherung der Dateistatistiken war erfolgreich")
    except Exception as e:
        print("Speicherung der Dateistatistiken war nicht erfolgreich")
        print(e)

    # Speicherung der besuchten Webseiten ohne Dateiendung
    try:
        with open(os.path.join(ausgabeordner, "visited.csv"), "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Besuchte Webseiten ohne Dateiendung"])
            for url in besuchte_seiten:
                writer.writerow([url])
        print("Speicherung der besuchten Webseiten war erfolgreich")
    except Exception as e:
        print("Speicherung der besuchten Webseiten war nicht erfolgreich")
        print(e)

    # Speicherung der besuchten Webseiten mit Dateiendung
    try:
        with open(os.path.join(ausgabeordner, "visited_files.csv"), "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Besuchte Webseiten mit Dateiendung", "Extension"])
            for url in besuchte_datei_seiten:
                dateiart = ermittle_dateiart_von_url(url)
                writer.writerow([url, dateiart])
        print("Speicherung der besuchten Webseiten mit Dateiendung war erfolgreich")
    except Exception as e:
        print("Speicherung der besuchten Webseiten mit Dateiendung war nicht erfolgreich")
        print(e)

