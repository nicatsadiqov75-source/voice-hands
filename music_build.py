"""Builds music_library.json: real, well-known songs by mood and language, each one found on YouTube with at least a million views."""
import json
import os
from concurrent.futures import ThreadPoolExecutor

import music

SONGS = {
 "az": {
  "energetic": "Aygün Kazımova S.O.S;Aygün Kazımova Parol;Röya Gəl Danış;Röya Dəli Kimi;Röya Elçin Cəfərov Can;Uzeyir Mehdizade Yaxsi Olar;Talıb Tale Narın Narın;Röya Dosta",
  "happy": "Uzeyir Mehdizade Yaxsi Olar;Talıb Tale Narın Narın;Miri Yusif Ad Günü;Nadir Qafarzade Maral Maral;Röya Dosta;Ağadadaş Ağayev Dodağına Gülüş Qonub;Şebnem Tovuzlu A Leyla",
  "calm": "Miri Yusif Ağ Təyyarə;Miri Yusif Sənə Qurban;Röya Bahar;Aygün Kazımova Can Ol;Miri Yusif Tərki-Dünya;Talıb Tale Bilirsən ki",
  "romantic": "Miri Yusif Səndən1Dənədir;Röya Sənə Görə;Röya Tut Əlimdən;Talıb Tale Balım;Talıb Tale Sevmək Nədir;Aqsin Fateh Nefes Yarem;Şəbnəm Tovuzlu Ömrüm Günüm;Zamiq Hüseynov Əvəzsizim;Damla Menimsen",
  "sad": "Röya Düşürsən Tez-Tez Yada;Şəbnəm Tovuzlu Yar Ağladı;Şəbnəm Tovuzlu Unutmadinmi;Aygün Kazımova Vəfasızlar Unudulmur;Vasif Azimov Derdimi Dinle;Mübariz Tağıyev Yada Sal Məni;Damla Sevmisdim",
  "drive": "Qara 07 Azeri Kavkaz;Miri Yusif Mən Küləyəm;Röya Bəlkə Də;Röya Dəli Kimi;Okaber TABOO"},
 "tr": {
  "energetic": "Tarkan Şımarık;Tarkan Kuzu Kuzu;Tarkan Dudu;Tarkan Yolla;Serdar Ortaç Dansöz;Serdar Ortaç Poşet;Hadise Düm Tek Tek;Hande Yener Kırmızı;Kenan Doğulu Çakkıdı;Mustafa Sandal İsyankar;Gülşen Bangır Bangır;Murat Boz Janti;Demet Akalın Türkan;İsmail YK Bas Gaza;Simge Aşkın Olayım;Edis Martılar",
  "happy": "İbrahim Tatlıses Mavi Mavi;Sezen Aksu Hadi Bakalım;Sezen Aksu Şinanay;Mustafa Sandal Araba;Ajda Pekkan Yakar Geçerim;Tarkan Şımarık;Ebru Gündeş Çingenem;Kenan Doğulu Çakkıdı;Barış Manço Domates Biber Patlıcan",
  "calm": "Zülfü Livaneli Leylim Ley;Barış Manço Gülpembe;Barış Manço Dağlar Dağlar;Cem Karaca Islak Islak;Duman Senden Daha Güzel;Yeni Türkü Telli Telli;Teoman Paramparça;Sertab Erener Olsun;Sezen Aksu Küçüğüm;Yeni Türkü Aşk Yeniden",
  "romantic": "Murat Göğebakan Vurgunum;Mahsun Kırmızıgül Belalım;İbrahim Tatlıses Haydi Söyle;Kıraç Endamın Yeter;Mustafa Ceceli Sevgilim;Tarkan Beni Çok Sev;Rafet El Roman Kalbine Sürgün;İbrahim Tatlıses Bir Kulunu Çok Sevdim;Mustafa Ceceli Es;Murat Göğebakan Ay Yüzlüm",
  "sad": "Ahmet Kaya Kum Gibi;Ahmet Kaya Söyle;Ahmet Kaya Hani Benim Gençliğim;Ahmet Kaya Giderim;Ahmet Kaya Ağladıkça;Ahmet Kaya Nereden Bileceksiniz;Müslüm Gürses Nilüfer;Müslüm Gürses Affet;Müslüm Gürses Sensiz Olmaz;Müslüm Gürses İtirazım Var;Azer Bülbül Zoruna Mı Gitti;Azer Bülbül Duygularım;Yıldız Tilbe Delikanlım;Orhan Gencebay Batsın Bu Dünya",
  "drive": "Barış Manço Dönence;Cem Karaca Tamirci Çırağı;Duman Her Şeyi Yak;Haluk Levent Elfida;maNga Bir Kadın Çizeceksin;Tarkan Yolla;Ahmet Kaya Giderim;Murat Göğebakan Vurgunum;Edis Martılar"},
 "ru": {
  "energetic": "Руки Вверх Крошка моя;Руки Вверх 18 мне уже;Звери Районы кварталы;Little Big Skibidi;Градусы Режиссёр;Дискотека Авария Небо;Макс Корж Жить в кайф;HammAli Navai Пустите меня на танцпол",
  "happy": "Григорий Лепс Самый лучший день;Руки Вверх Крошка моя;Время и Стекло Имя 505",
  "calm": "Кино Звезда по имени Солнце;Баста Сансара;Zivert Life;Miyagi I Got Love;Макс Корж Малый повзрослел;Сплин Выхода нет;ДДТ Что такое осень",
  "romantic": "EMIN JONY Камин;JONY Комета;JONY Аллея;Artik Asti Неделимы;HammAli Navai Птичка;Звери До скорой встречи;Макс Барских Туманы",
  "sad": "Григорий Лепс Рюмка водки на столе;Баста Сансара;ДДТ Что такое осень;Сплин Выхода нет;Земфира Хочешь",
  "drive": "Кино Группа крови;Кино Звезда по имени Солнце;Би-2 Полковнику никто не пишет;Макс Корж Малый повзрослел;Би-2 Мой рок-н-ролл"},
 "en": {
  "energetic": "Dua Lipa Levitating;Daft Punk Get Lucky;Bruno Mars Uptown Funk;Avicii Levels;Avicii Wake Me Up;The Weeknd Blinding Lights;Michael Jackson Billie Jean;Calvin Harris Summer",
  "happy": "Pharrell Williams Happy;Bruno Mars Uptown Funk;ABBA Dancing Queen;Justin Timberlake Can't Stop the Feeling;Boney M Daddy Cool;Modern Talking Cheri Cheri Lady",
  "calm": "Coldplay Yellow;Passenger Let Her Go;Norah Jones Don't Know Why;Louis Armstrong What a Wonderful World;Ed Sheeran Photograph",
  "romantic": "Ed Sheeran Perfect;John Legend All of Me;Whitney Houston I Will Always Love You;Bryan Adams Everything I Do;Elvis Presley Can't Help Falling in Love",
  "sad": "Adele Someone Like You;Sam Smith Stay With Me;Passenger Let Her Go;James Blunt Goodbye My Lover",
  "drive": "Queen Don't Stop Me Now;Eagles Hotel California;Survivor Eye of the Tiger;Dire Straits Sultans of Swing;AC/DC Highway to Hell;OneRepublic Counting Stars"}}

if __name__ == "__main__":
    def one(job):
        lang, mood, s = job
        try:
            ok = [v for v in music.search(s)[:8] if 100 <= v["sec"] <= 600 and v["views"] >= 1_000_000 and music._same(s, v, 0.75)
                  and not any(x in v["title"].lower() for x in ("karaoke", "remix", "mashup", "a$ap", "караоке", "концерт", "cover", "reaction", "live", "konser"))]
        except Exception as e:
            return job, None, repr(e)[:60]
        return job, max(ok, key=lambda v: v["views"], default=None), ""
    jobs = [(l, m, s) for l, d in SONGS.items() for m, x in d.items() for s in x.split(";")]
    with ThreadPoolExecutor(6) as ex:
        got = list(ex.map(one, jobs))
    out = [{**v, "lang": l, "mood": m, "song": s} for (l, m, s), v, _ in got if v]
    with open(os.path.join(music.HERE, "music_library.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=0)
    print(f"найдено {len(out)} из {len(jobs)}")
    for j, v, e in got:
        print("НЕТ " if not v else "    ", *j[:2], "|", j[2], "→", (v["title"][:55], f"{v['views'] // 10**6} млн", v["who"][:20]) if v else e)
