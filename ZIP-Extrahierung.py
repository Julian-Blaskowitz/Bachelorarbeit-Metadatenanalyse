import os
import csv
import requests
import zipfile
from collections import Counter
import re
import glob

# Speichert alle einzigartigen Dateinamen
extrahierte_zips = set()

# Funktion die aus einem Link den Teil extrahiert welcher den Dateinamen darstellt
def finde_dateiname_aus_url(url):

    # Regulärer Ausdruck welcher den letzten Schrägstrich und alle Teile danach findet
    match = re.search(r"/([^/]+)$", url)
    if match:

        # der gefundene Textauszug aus dem regulären Ausdruck ohne den Schrägstrich
        return match.group(1)
    else:
        raise Exception("Falsche Linkeingabe")
    
# Funktion die aus einem Pfad den Teil extrahiert welcher den Dateinamen darstellt
def finde_dateiname_aus_pfad(path):
    dateiname = os.path.basename(path)
    if dateiname:
        return dateiname
    else:
        raise Exception("Ungültiger Pfad: " + path)
    
# Funktion die aus einem Pfad den Teil extrahiert welcher die Extension darstellt
def finde_dateiart_aus_dateiname(path):

    dateiart = os.path.splitext(path)[1]
    if dateiart == ".jpeg":
        dateiart == ".jpg"
    if dateiart:
        return dateiart
    else:
        print("Keine Extension gefunden im Pfad: " + path)

# Funktion welche eine zip Datei downloadet und den kompletten Pfad zu dieser Datei ausgibt
def downloade_zip_datei(url, download_verzeichnis):

    dateiname = finde_dateiname_aus_url(url)
    lokaler_pfad = os.path.join(download_verzeichnis, dateiname)

    try:
        response = requests.get(url)
        response.raise_for_status()
        with open(lokaler_pfad, "wb") as f:
            f.write(response.content)
        return lokaler_pfad
    except Exception as e:
        print("Die zip Datei aus dem Link " + str(url) + " konnte nicht gedownloadet werden")
        return None
    
# Funktion welche alle Inhalte einer zip Dateien im jeweiligen Ordner entpackt
def extrahiere_zip_datei(zip_pfad):

    dateiname = os.path.basename(zip_pfad)

    try:
        # Entpackt wird immer im Ordner in dem die zip Datei vorhanden ist
        extrahierungs_pfad = os.path.dirname(zip_pfad)

        # entpacken der Dateien und return als Liste der entpackten Dateien
        with zipfile.ZipFile(zip_pfad, "r") as zip_ref:

            # Speichert entpackte Dateien
            extahierte_dateien = []

            # zip_ref.namelist() gibt den Inhalt der zip Datei wieder inklusive normaler Ordner und Dateien
            # in den folgenden Zeilen wird nur auf Datein gefiltert da die Ordnerstruktur vernachlässigt werden kann
            # Beispiel:
            # voll/                  -> wird gefilter
            # voll/leer/             -> wird gefiltert
            # voll/datei.txt         -> keine Filterung und Extrahierung
            # voll/weitere_zip.zip   -> keine Filterung und Extrahierung

            # Loop über alle zip Inhalte
            for content in zip_ref.namelist():

                if not content.endswith("/"):
                    # Datei gefunden

                    # Extrahierung und Erfassung
                    zip_ref.extract(content, extrahierungs_pfad)
                    extahierte_dateien.append(content)
            
            # Prüfen welche Dateien neu sind
            neue_dateien = set(extahierte_dateien) - extrahierte_zips
            # Neue Dateien erfassen
            extrahierte_zips.update(neue_dateien)
            return neue_dateien
    except Exception as e:
        raise Exception("Fehler beim entpacken der zip Datei " + dateiname)

# Funktion welche überprüft ob zip Dateien in einem Ordner sind
def ueberpruefe_order_auf_zip_dateien(extract_dir):
    if any(fname.endswith(".zip") for fname in os.listdir(extract_dir)):
        return True
    return False

def rekursive_zip_extrahierung(extrahierungs_ordner):

    # beim ersten Aufruf der Funktion ist dieser Wert immer true, danach kann er auf False gesetzt werden wenn alle zip Dateien entpackt sind
    neue_zip_dateien = True

    while neue_zip_dateien:

        # Erstannahme dass keine neuen zip Dateien gefunden wurden
        neue_zip_dateien = False

        # Durchsuchen des Ordners auf zip Dateien mir Untersuchung der Unterstrukturen in den Ordnern durch recursive = True
        zip_dateipfade = glob.glob(extrahierungs_ordner + "/**/*.zip", recursive=True)

        # Loop über alle gefundenen zip Dateien im Ordner
        for dateipfad in zip_dateipfade:
            
            # Name der zip Datei ermitteln
            dateiname = finde_dateiname_aus_pfad(dateipfad)

            if not dateiname in extrahierte_zips:
                # Die zip Datei ist neu

                # hinzufügen zu den bereits entpacken zip Dateien
                extrahierte_zips.add(dateiname)
                # Dateien der zip Datei extrahieren
                extrahierte_dateien = extrahiere_zip_datei(dateipfad) 

                # Überprüfung auf neue zip Dateien falls diese noch nicht gefunden worden sind
                if not neue_zip_dateien:
                    for extrahierte_datei in extrahierte_dateien:
                        if extrahierte_datei.endswith(".zip"):
                            neue_zip_dateien = True
                            break

            # Die zip Datei wird in jedem Fall gelöscht egal ob sie neu ist oder nicht
            try:
                os.remove(dateipfad)
            except Exception as e:
                print("Fehler beim löschen der zip Datei " + dateiname)

def zaehle_extrahierte_dateien(extrahierungs_pfad):
    
    # Zählt die Extensionsvorkommen
    dateiarten_counter = Counter()

    # es befinden sich nur noch Dateien im Ordner deshalb ist die Zuweisung von files = os.listdir so korrekt
    dateien = os.listdir(extrahierungs_pfad)
    for datei in dateien:

        # Extension herausfinden und Zähler updaten
        dateiart = finde_dateiart_aus_dateiname(datei)
        dateiarten_counter[dateiart] += 1

    return dateiarten_counter

def extrahiere_zip_dateien(datei_urls, extrahierungs_ordner):
    os.makedirs(extrahierungs_ordner, exist_ok=True)

    # Alle zip Dateien aus bereinigte_besuchte_datei_urls downloaden
    with open(datei_urls, newline="", encoding="utf-8") as csv_datei:
        reader = csv.reader(csv_datei)
        for row in reader:
            if len(row) <= 1:
                # erste Reihe der csv Datei immer überspringen
                continue
            url = row[0]
            dateiart = row[1]
            if dateiart == ".zip":
                zip_dateipfad = downloade_zip_datei(url, extrahierungs_ordner)
                if zip_dateipfad:
                    # Wenn die zip Datei erfolgreich gedowndloadet wurde dann wird sie in ihrem Ordner entpackt

                    entpackt = False
                    try:
                        extrahiere_zip_datei(zip_dateipfad)
                        entpackt = True
                    except Exception as e:
                        print("Fehler beim entpacken der zip Datei " + str(finde_dateiname_aus_url(url)))
                    
                    try:
                        os.remove(zip_dateipfad)
                        if not entpackt:
                            print("Die zip Datei wurde gelöscht ohne dass ihr Inhalt entpackt werden konnte")
                    except Exception as e:
                        print("Löschen der zip Datei " + str(finde_dateiname_aus_url(url)) + " war nicht möglichen")

    # Weitere zip Dateien rekursiv entpacken falls vorhanden
    if ueberpruefe_order_auf_zip_dateien:
        rekursive_zip_extrahierung(extrahierungs_ordner)

    # Extensions zählen
    dateiarten_zaehler = zaehle_extrahierte_dateien(extrahierungs_ordner)

    # Zusammenfassung printen
    for dateiart, zaehler in dateiarten_zaehler.items():
        print("Anzahl der " + dateiart + " Dateien: " + str(zaehler))

if __name__ == "__main__":
    input_csv = r"C:\Users\julian\Desktop\Bachelorarbeit\WHS_Statistiken\cleaned_visited_files.csv"
    output_csv = r"C:\Users\julian\Desktop\Bachelorarbeit\WHS_Statistiken\zip\zip_inhalte"
    extrahiere_zip_dateien(input_csv, output_csv)
