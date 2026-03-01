import csv
import os
import requests
import re
import hashlib

# Speichert alle bisher gefundenen Hashwerte der Dateien als Set
datei_hashes = set()
# Speichert alle einzigartigen Dateinamen
einzigartige_dateinamen = set()

# Besuchte Links des Crawlers welche Dateien darstellen
datei_url_quelldatei = r"C:\Users\julian\Desktop\Bachelorarbeit\WHS_Statistiken\visited_files.csv"

# Ort an dem die Dateien gespeichert werden
png_pfad = r"C:\Users\julian\Desktop\Bachelorarbeit\WHS_Statistiken\downloads\png"
jpg_pfad = r"C:\Users\julian\Desktop\Bachelorarbeit\WHS_Statistiken\downloads\jpg"
pdf_pfad = r"C:\Users\julian\Desktop\Bachelorarbeit\WHS_Statistiken\downloads\pdf"

# Funktion die aus einem Link den Teil extrahiert welcher den Dateinamen darstellt
def ermittle_dateinamen_aus_url(url):

    # Regulärer Ausdruck welcher den letzten Schrägstrich und alle Teile danach findet
    match = re.search(r"/([^/]+)$", url)
    if match:

        # der gefundene Textauszug aus dem regulären Ausdruck ohne den Schrägstrich
        return match.group(1)
    else:
        raise Exception("Falsche Linkeingabe")

# Funktion zur Überprüfung auf Duplikate
def ist_doppelt(content):
    file_hash = berechne_hash(content)
    if file_hash in datei_hashes:
        return True
    else: 
        datei_hashes.add(file_hash)
        return False

# Funktion zur Berechnung des Hashwerts einer Datei
def berechne_hash(content):
    return hashlib.sha256(content).hexdigest()

# Funktion die einen eindeutigen Dateinamen bildet
def bilde_eindeutigen_dateinamen(dateiname):
    base = os.path.splitext(dateiname)[0]
    ext = os.path.splitext(dateiname)[1]

    eindeutiger_dateiname = dateiname

    counter = 1
    while eindeutiger_dateiname in einzigartige_dateinamen:
        counter += 1
        eindeutiger_dateiname = base + str(counter) + ext

    einzigartige_dateinamen.add(eindeutiger_dateiname)
    return eindeutiger_dateiname

# Funktion die mit Hilfe einer Url die darin enthaltene Datei downloadet
def downloade_von_url(url, dateifpad):
    try:
        filename = ermittle_dateinamen_aus_url(url)
    except Exception as e:
        print(e)
        return "fehlgeschlagen"

    try:
        response = requests.get(url)
        response.raise_for_status()
        content = response.content

        if ist_doppelt(content):
            return "duplikat"

        eindeutiger_dateiname = bilde_eindeutigen_dateinamen(filename)
        speicherpfad = os.path.join(dateifpad, eindeutiger_dateiname)

        with open(speicherpfad, "wb") as f:
            f.write(content)

        return "erfolgreich"

    except requests.exceptions.RequestException as e:
        return "fehlgeschlagen"

#Funktion welche alle Dateien downloadet und ein Protokoll liefert
def downloade_dateien(url_speicherpfad):

    # Dateistatistiken
    statistiken = { "png": {"ok": 0, "fehlgeschlagen": 0, "duplikat": 0},
                    "jpg": {"ok": 0, "fehlgeschlagen": 0, "duplikat": 0},
                    "pdf": {"ok": 0, "fehlgeschlagen": 0, "duplikat": 0},}

    # Öffnen der csv Datei
    with open(url_speicherpfad, "r", encoding="utf-8") as csvfile:

        datareader = csv.reader(csvfile)

        # Loop über alle Dateien
        for row in datareader:
            if len(row) <= 1:
                # Erste Zeile überspringen weil in der csv Datei nur die Beschreibung dort steht
                continue

            url = row[0]
            dateiart = row[1][1:]
            if dateiart == "jpeg":
                dateiart = "jpg"

            status = ""
            # Status Code zuweisen 
            if dateiart == "png":
                status = downloade_von_url(url, png_pfad)
            elif dateiart == "jpg":
                status = downloade_von_url(url, jpg_pfad)
            elif dateiart == "pdf":
                status = downloade_von_url(url, pdf_pfad)
            else:
                continue

            if status == "erfolgreich":
                statistiken[dateiart]["ok"] += 1
            elif status == "duplikat":
                statistiken[dateiart]["duplikat"] += 1
            else:
                statistiken[dateiart]["fehlgeschlagen"] += 1

    return statistiken
        

if __name__ == "__main__":
    statistiken = downloade_dateien(datei_url_quelldatei)
    for dateiart in statistiken:
        werte = statistiken[dateiart]
        
        print("Für die Extension " + str(dateiart) + " gab es folgende Ergebnisse:")
        print(str(werte["ok"]) + " Dateien wurden erfolgreich gedownloadet.")
        print(str(werte["fehlgeschlagen"]) + " Dateien konnten nicht gedownloadet werden.")
        print(str(werte["duplikat"]) + " Duplikate wurden erkannt und übersprungen.")