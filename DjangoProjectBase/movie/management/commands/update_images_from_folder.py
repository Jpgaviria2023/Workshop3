import os
import re
import unicodedata
from collections import Counter
from django.core.management.base import BaseCommand
from django.conf import settings
from movie.models import Movie

def normalize_text(s: str) -> str:
    if not s:
        return ""
    # Quitar acentos/diacríticos y convertir a ASCII
    s = unicodedata.normalize("NFKD", s)
    s = s.encode("ascii", "ignore").decode("ascii")
    s = s.strip()
    return s

def slugify_simple(s: str) -> str:
    s = normalize_text(s).lower()
    s = re.sub(r'[^a-z0-9]+', '_', s)
    s = re.sub(r'_+', '_', s).strip('_')
    return s

def tokens_from(s: str):
    s = normalize_text(s).lower()
    # separar por espacios y signos que suelen aparecer en filenames
    tokens = re.split(r"[^\w]+", s)
    return [t for t in tokens if t]

class Command(BaseCommand):
    help = "Asignar imágenes desde media/movie/images/ a cada Movie.image (m_<titulo>.*), con matching robusto."

    def handle(self, *args, **kwargs):
        images_folder = os.path.join(settings.BASE_DIR, 'media', 'movie', 'images')
        if not os.path.isdir(images_folder):
            self.stderr.write(self.style.ERROR(f"Carpeta de imágenes no encontrada: {images_folder}"))
            return

        # Lista de archivos reales en la carpeta (mantener nombres originales)
        files = os.listdir(images_folder)
        files_lower = {f.lower(): f for f in files}  # map lowercase -> original filename

        movies = Movie.objects.all()
        total = movies.count()
        self.stdout.write(f"Found {total} movies. Searching images in: {images_folder}")

        updated_count = 0
        for movie in movies:
            title = (movie.title or "").strip()
            if not title:
                self.stderr.write(f"Skipping movie with empty title (id={getattr(movie,'id', 'N/A')})")
                continue

            norm = normalize_text(title)
            slug = slugify_simple(title)
            t_tokens = tokens_from(title)

            # Generar candidatos explícitos a probar (varias variantes)
            candidates = []
            prefixes = ["m_", "m-","m " ,""]  # probamos con prefijos y sin prefijo
            separators = [' ', '_', '-', '']  # espacios, guiones bajos, guiones, sin separador
            base_variants = set()
            # variantes directas
            base_variants.add(norm)
            base_variants.add(norm.replace(" ", "_"))
            base_variants.add(norm.replace(" ", "-"))
            base_variants.add(slug)
            # variantes sin artículos iniciales comunes (ing y esp)
            for art in ["the ", "a ", "an ", "el ", "la ", "los ", "las ", "un ", "una "]:
                if norm.lower().startswith(art):
                    base_variants.add(norm[len(art):].strip())
                    base_variants.add(slugify_simple(norm[len(art):].strip()))

            # crear candidatos combinando prefijo + variante + ext
            exts = ['.png', '.jpg', '.jpeg', '.webp']
            for pv in base_variants:
                for p in prefixes:
                    for sep in separators:
                        name = f"{p}{pv.replace(' ', sep)}"
                        # limpiar espacios extra
                        name = re.sub(r'\s+', ' ', name).strip()
                        for ext in exts:
                            candidates.append((name + ext).lower())

            # También probar naming sin prefijo 'm_'
            for pv in base_variants:
                for ext in exts:
                    candidates.append((pv + ext).lower())

            # Deduplicar manteniendo orden conservador
            seen = set()
            candidates_filtered = []
            for c in candidates:
                if c not in seen:
                    seen.add(c)
                    candidates_filtered.append(c)

            # Buscar coincidencia exacta entre candidatos y archivos existentes
            found_filename = None
            for cand in candidates_filtered:
                if cand in files_lower:
                    found_filename = files_lower[cand]  # nombre real con mayúsculas original
                    reason = f"matched candidate {cand}"
                    break

            # Si no hay match exacto, intentar matching por tokens (scoring)
            if not found_filename:
                if t_tokens:
                    best_file = None
                    best_score = 0.0
                    title_token_set = set(t_tokens)
                    for f_lower, orig_name in files_lower.items():
                        # normalizamos el filename a tokens
                        fname_no_ext = os.path.splitext(f_lower)[0]
                        fname_tokens = set(re.split(r"[^\w]+", fname_no_ext))
                        fname_tokens = {t for t in fname_tokens if t}
                        if not fname_tokens:
                            continue
                        # score = intersection / title_tokens_count
                        inter = title_token_set.intersection(fname_tokens)
                        score = len(inter) / max(1, len(title_token_set))
                        # También penalizamos si filename is very short
                        if score > best_score:
                            best_score = score
                            best_file = orig_name
                    # elegimos si el mejor score es suficientemente alto (umbral)
                    if best_score >= 0.5:
                        found_filename = best_file
                        reason = f"token match (score={best_score:.2f})"
                    else:
                        # intentar substring: slug en filename
                        for f_lower, orig_name in files_lower.items():
                            if slug in f_lower:
                                found_filename = orig_name
                                reason = "substring slug match"
                                break

            if not found_filename:
                self.stderr.write(f"No image found for: '{title}'. Tried samples: {candidates_filtered[:6]}")
                continue

            # Ruta relativa para almacenar en el modelo (coherente con MEDIA)
            relative_path = os.path.join('movie', 'images', found_filename).replace('\\', '/')
            try:
                # si el field es ImageField, asignar la ruta relativa suele funcionar
                movie.image = relative_path
                movie.save()
                updated_count += 1
                self.stdout.write(self.style.SUCCESS(f"Updated: '{title}' -> {relative_path} ({reason})"))
            except Exception as e:
                self.stderr.write(self.style.ERROR(f"Failed to save image for '{title}': {e}"))

        self.stdout.write(self.style.SUCCESS(f"Finished. Updated {updated_count} of {total} movies."))
