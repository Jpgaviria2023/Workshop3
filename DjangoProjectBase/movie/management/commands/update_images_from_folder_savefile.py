import os
import re
import unicodedata
from django.core.management.base import BaseCommand
from django.conf import settings
from django.core.files import File
from movie.models import Movie

def normalize(s):
    s = s or ""
    s = unicodedata.normalize("NFKD", s)
    s = s.encode("ascii", "ignore").decode("ascii")
    return re.sub(r'\s+',' ', s).strip()

def slugify_simple(s):
    s = normalize(s).lower()
    s = re.sub(r'[^a-z0-9]+', '_', s)
    s = re.sub(r'_+', '_', s).strip('_')
    return s

class Command(BaseCommand):
    help = "Asignar imágenes desde media/movie/images/ usando movie.image.save() para que Django maneje el storage."

    def handle(self, *args, **kwargs):
        # Determinar carpeta de imágenes
        media_root = getattr(settings, "MEDIA_ROOT", None)
        if not media_root:
            self.stderr.write(self.style.ERROR("MEDIA_ROOT no está definido en settings.py"))
            return

        images_folder = os.path.join(media_root, 'movie', 'images')
        if not os.path.isdir(images_folder):
            self.stderr.write(self.style.ERROR(f"Carpeta no encontrada: {images_folder}"))
            return

        # Map lowercase -> original filename para matching rápido
        files = {f.lower(): f for f in os.listdir(images_folder) if os.path.isfile(os.path.join(images_folder, f))}
        if not files:
            self.stderr.write(self.style.ERROR(f"No hay archivos en {images_folder}"))
            return

        movies = Movie.objects.all()
        total = movies.count()
        self.stdout.write(f"Found {total} movies. Images folder: {images_folder}")

        updated = 0
        for movie in movies:
            title = normalize(movie.title)
            if not title:
                continue

            # generar candidatos simples y slug
            slug = slugify_simple(title)
            candidates = []
            exts = ['.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp']
            # variantes comunes
            candidates += [f"m_{title}{ext}".lower() for ext in exts]
            candidates += [f"m_{title.replace(' ', '_')}{ext}".lower() for ext in exts]
            candidates += [f"{slug}{ext}".lower() for ext in exts]
            candidates += [f"m_{slug}{ext}".lower() for ext in exts]
            candidates += [f"{title}{ext}".lower() for ext in exts]
            # deduplicar manteniendo orden
            seen = set()
            candidates = [c for c in candidates if not (c in seen or seen.add(c))]

            found = None
            for c in candidates:
                if c in files:
                    found = files[c]
                    reason = f"candidate match {c}"
                    break

            # fallback: buscar filename que contenga el slug (substring)
            if not found:
                for f_lower, orig in files.items():
                    if slug and slug in f_lower:
                        found = orig
                        reason = "slug substring match"
                        break

            # fallback 2: buscar mejor match por tokens (simple)
            if not found:
                title_tokens = set(re.split(r"[^\w]+", title.lower()))
                best = None
                bestscore = 0.0
                for f_lower, orig in files.items():
                    fname_no_ext = os.path.splitext(f_lower)[0]
                    f_tokens = set(re.split(r"[^\w]+", fname_no_ext))
                    if not f_tokens:
                        continue
                    inter = title_tokens.intersection(f_tokens)
                    score = len(inter) / max(1, len(title_tokens))
                    if score > bestscore:
                        bestscore = score
                        best = orig
                if best and bestscore >= 0.4:
                    found = best
                    reason = f"token match score {bestscore:.2f}"

            if not found:
                self.stderr.write(self.style.WARNING(f"No image found for: '{movie.title}' (tried {len(candidates)} candidates)"))
                continue

            fullpath = os.path.join(images_folder, found)
            try:
                with open(fullpath, 'rb') as f:
                    django_file = File(f)
                    # guardamos usando save() para que Django cree el FieldFile correctamente
                    # Nombre final en storage será 'movie/images/<found>'
                    final_name = os.path.join('movie', 'images', found).replace("\\", "/")
                    # Si el campo es ImageField, .save() espera el nombre final (sin MEDIA_ROOT)
                    movie.image.save(found, django_file, save=True)
                updated += 1
                self.stdout.write(self.style.SUCCESS(f"Saved: {movie.title} -> {found} ({reason})"))
            except Exception as e:
                self.stderr.write(self.style.ERROR(f"Failed saving {movie.title}: {e}"))

        self.stdout.write(self.style.SUCCESS(f"Finished. Updated {updated} of {total} movies."))
