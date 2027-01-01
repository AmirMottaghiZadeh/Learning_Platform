"""Supplement and herbal monographs, held in the app's own database.

The source of truth is the pipeline's ``supplements_herbal.db`` snapshot: one
row per ingredient (labelled ``supplement``, ``herbal`` or ``other``), a
Persian monograph per ingredient, and the Iranian products each ingredient is
tagged to. ``import_supplements`` loads it into these tables; from then on the
app reads the database, never the snapshot file -- the same arrangement the
drug formulary uses (``import_openfda``).

The monograph's text lives one row per named section
(:class:`MonographSection`) rather than as 32 wide columns, so the section
list can change without a migration and a re-import can rewrite one section
at a time. The store's shelf is stored on the ingredient as ``shelf``:
for supplements it is the snapshot's own category, for herbal monographs it
is derived from the monograph's stated uses (see categories.herbal_category),
computed once at import rather than on every request.
"""

from django.db import models


class Store(models.TextChoices):
    SUPPLEMENT = "supplement", "Supplement"
    HERBAL = "herbal", "Herbal"
    OTHER = "other", "Other"


# The named sections a monograph can carry, in reading order. The key is the
# snapshot's column prefix (``dosage_fa`` / ``dosage_en`` -> "dosage").
SECTION_KEYS = [
    "summary",
    "identity",
    "function",
    "uses",
    "evidence",
    "dosage",
    "forms",
    "sources",
    "reference_intakes",
    "deficiency",
    "excess",
    "warnings",
    "contraindications",
    "adverse",
    "interactions",
    "pregnancy",
]


class Ingredient(models.Model):
    """One monograph's subject: a supplement, a herb, or (kept but not shown)
    an ingredient the pipeline labelled ``other``."""

    # The snapshot's own row id: stable across re-imports, and what the app's
    # URLs carry, so a reload never changes a monograph's address.
    external_id = models.PositiveIntegerField(unique=True)
    store = models.CharField(max_length=16, choices=Store.choices, db_index=True)
    name_fa = models.CharField(max_length=200, blank=True)
    name_en = models.CharField(max_length=200, blank=True)
    # The snapshot's category as written ("vitamin", "botanical", ...).
    category = models.CharField(max_length=40, blank=True)
    # The shelf the app groups it under -- see the module docstring.
    shelf = models.CharField(max_length=40, blank=True, db_index=True)
    # The snapshot's aliases_json, kept as text so a search can match it.
    aliases = models.TextField(blank=True)

    class Meta:
        ordering = ["shelf", "name_fa", "name_en"]

    def __str__(self):
        return self.name_fa or self.name_en


class Monograph(models.Model):
    ingredient = models.OneToOneField(Ingredient, on_delete=models.CASCADE, related_name="monograph")
    # The citation line the snapshot carries ("NIH ODS -- ...").
    source_note = models.TextField(blank=True)

    def __str__(self):
        return f"Monograph<{self.ingredient_id}>"


class MonographSection(models.Model):
    monograph = models.ForeignKey(Monograph, on_delete=models.CASCADE, related_name="sections")
    key = models.CharField(max_length=32)
    text_fa = models.TextField(blank=True)
    text_en = models.TextField(blank=True)

    class Meta:
        unique_together = [("monograph", "key")]
        ordering = ["monograph_id", "key"]

    def __str__(self):
        return f"{self.monograph_id}/{self.key}"


class Product(models.Model):
    """An Iranian product registered with IFDA, as the snapshot lists it."""

    kind = models.CharField(max_length=32)
    irc_no = models.CharField(max_length=32)
    name_fa = models.CharField(max_length=255, blank=True)
    name_en = models.CharField(max_length=255, blank=True)
    producer = models.CharField(max_length=255, blank=True)

    class Meta:
        unique_together = [("kind", "irc_no")]
        ordering = ["kind", "name_fa", "name_en"]

    def __str__(self):
        return self.name_fa or self.name_en


class ProductIngredient(models.Model):
    """A product's tag to one active ingredient."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="ingredient_tags")
    ingredient = models.ForeignKey(Ingredient, on_delete=models.CASCADE, related_name="product_tags")

    class Meta:
        unique_together = [("product", "ingredient")]
        ordering = ["product_id", "ingredient_id"]
