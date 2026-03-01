import csv

def entferne_gz_endung(input_csv,output_csv):

    datei_urls = []
    
    # csv Datei öffnen und .gz Urls beheben
    with open(input_csv, newline="", encoding="utf-8") as input_csv:
        reader = csv.reader(input_csv)
        for row in reader:
            if len(row) <= 1:
                # erste Reihe kann bei csv Dateien immer übersprungen werden
                continue
            url = row[0]
            dateiart = row[1]
            if url.endswith(".gz"):
                # bei gefundener .gz Endung wird diese entfernt und die extension aktualisiert
                url = url[:-3]
                dateiart = url.rsplit(".", 1)[-1]
            datei_urls.append([url, dateiart])

    # die neuen Links werden in einer eigenen Datei gespeichert
    with open(output_csv, "w", newline="", encoding="utf-8") as output_csv:
        writer = csv.writer(output_csv)
        writer.writerows(datei_urls)

if __name__ == "__main__":
    # Datei mit .gz Urls
    input_csv = r"C:\Users\julian\Desktop\Bachelorarbeit\WHS_Statistiken\visited_files.csv"
    # neue Datei welche diese Endungen nicht mehr hat
    output_csv = r"C:\Users\julian\Desktop\Bachelorarbeit\WHS_Statistiken\cleaned_visited_files.csv"
    entferne_gz_endung(input_csv,output_csv)
