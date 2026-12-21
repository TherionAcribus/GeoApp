# Échantillons audio des tests

Fichiers d'une seconde (sinus à 440 Hz, 22 050 Hz, mono) produits par ffmpeg
(build gyan.dev du 2026-06-15) le 2026-12-21, pour vérifier que le moteur lit
ce qu'écrivent les vrais logiciels. Les cas de stéganographie sont fabriqués
dans les tests à partir de ces fichiers ; les WAV et AIFF sont construits en
Python (`backend/tests/test_audio_engine.py`).

```sh
C='Final N 48° 51.123 E 002° 17.456'
ffmpeg -f lavfi -i "sine=frequency=440:duration=1:sample_rate=22050" -ac 1 tone.wav
# cover.png / cover.jpg : carré rouge 64×64 dessiné avec Pillow
ffmpeg -i tone.wav -i cover.png -map 0 -map 1 -c:a libmp3lame -b:a 32k -id3v2_version 3 -write_id3v1 1 \
  -metadata title=Mystere -metadata artist=Owner -metadata "comment=$C" -c:v png \
  -metadata:s:v comment="Cover (front)" tagged_id3v23.mp3
ffmpeg -i tone.wav -c:a libmp3lame -b:a 32k -id3v2_version 4 -metadata title=Mystere -metadata "comment=$C" tagged_id3v24.mp3
ffmpeg -i tone.wav -c:a libmp3lame -b:a 32k -id3v2_version 0 -write_xing 0 plain.mp3
ffmpeg -i tone.wav -i cover.png -map 0 -map 1 -c:a flac -metadata title=Mystere -metadata "description=$C" \
  -c:v png -disposition:v attached_pic tagged.flac
ffmpeg -i tone.wav -c:a libvorbis -q:a 0 -metadata title=Mystere -metadata "description=$C" tagged.ogg
ffmpeg -i tone.wav -c:a libopus -b:a 16k -metadata title=Mystere -metadata "description=$C" tagged.opus
ffmpeg -i tone.wav -i cover.jpg -map 0 -map 1 -c:a aac -b:a 32k -metadata title=Mystere -metadata "comment=$C" \
  -c:v copy -disposition:v attached_pic tagged.m4a
ffmpeg -i tone.wav -c:a aac -b:a 32k -f adts plain.aac
```
