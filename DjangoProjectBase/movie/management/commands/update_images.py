# movie/management/commands/update_images.py
import os
import base64
import requests
import unicodedata
from dotenv import load_dotenv
from django.core.management.base import BaseCommand
from django.conf import settings

try:
    from openai import OpenAI
except Exception:
    import openai
    OpenAI = None

from movie.models import Movie

def safe_filename(s: str) -> str:
    if not s:
        return "image"
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = "".join(c if c.isalnum() or c in (' ', '_', '-') else '_' for c in s)
    s = s.strip().replace(' ', '_')
    return s or "image"

class Command(BaseCommand):
    help = "Generar imágenes para películas (solo la primera) usando OpenAI y guardarlas en media/movie/images/"

    def handle(self, *args, **kwargs):
        # carga .env desde la raíz del proyecto
        load_dotenv(os.path.join(settings.BASE_DIR, 'openAI.env'))
        api_key = os.environ.get('openai_apikey') or os.environ.get('OPENAI_API_KEY')
        if not api_key:
            self.stderr.write("OpenAI API key not found in env (openai_apikey).")
            return

        # init client
        if OpenAI:
            client = OpenAI(api_key=api_key)
        else:
            openai.api_key = api_key
            client = openai

        images_folder = os.path.join(settings.MEDIA_ROOT or os.path.join(settings.BASE_DIR, 'media'), 'movie', 'images')
        os.makedirs(images_folder, exist_ok=True)
        self.stdout.write(f"Images folder: {images_folder}")

        movies = Movie.objects.all()
        self.stdout.write(f"Found {movies.count()} movies (will process only the first).")

        for movie in movies:
            title = movie.title or "movie"
            safe_name = safe_filename(title)
            try:
                self.stdout.write(f"Generating image for: {title!r} ...")

                # llamada sin parámetros no soportados; tamaño válido
                if OpenAI:
                    response = client.images.generate(
                        model="gpt-image-1",
                        prompt=f"Movie poster of {title}",
                        size="1024x1024",
                        n=1,
                    )
                    data0 = response.data[0]
                else:
                    response = client.Image.create(prompt=f"Movie poster of {title}", n=1, size="1024x1024")
                    data0 = response['data'][0]

                image_url = None
                image_b64 = None

                # extraer url o b64_json
                if isinstance(data0, dict):
                    image_url = data0.get('url') or data0.get('image_url')
                    image_b64 = data0.get('b64_json') or data0.get('b64')
                else:
                    image_url = getattr(data0, 'url', None)
                    image_b64 = getattr(data0, 'b64_json', None)

                filename = f"m_{safe_name}.png"
                filepath = os.path.join(images_folder, filename)

                if image_url:
                    self.stdout.write(f"Downloading image from URL...")
                    r = requests.get(image_url, timeout=30)
                    r.raise_for_status()
                    with open(filepath, 'wb') as f:
                        f.write(r.content)
                elif image_b64:
                    self.stdout.write("Decoding base64 image...")
                    decoded = base64.b64decode(image_b64)
                    with open(filepath, 'wb') as f:
                        f.write(decoded)
                else:
                    raise RuntimeError("No image in API response (no url nor b64_json)")

                relative_path = os.path.join('movie', 'images', os.path.basename(filepath)).replace('\\', '/')
                movie.image = relative_path
                movie.save()
                self.stdout.write(self.style.SUCCESS(f"Saved image for {title!r} -> {relative_path}"))
            except Exception as e:
                self.stderr.write(self.style.ERROR(f"Failed for {title!r}: {type(e).__name__}: {e}"))
            break

        self.stdout.write(self.style.SUCCESS("Finished (processed first movie only)."))
