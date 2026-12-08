# Store session-owned quests and their ordered stops in the projected spatial database.
import uuid

from django.contrib.gis.db import models
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator

from places.models import Place
from places.validators import validate_geometry


class Adventure(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Matches the identity in the database-backed guest session, not an auth user.
    owner_uuid = models.UUIDField(db_index=True, editable=False)
    title = models.CharField(max_length=120)
    start = models.PointField(srid=2157, spatial_index=True, validators=[validate_geometry])
    radius_m = models.PositiveIntegerField(default=2000, validators=[MinValueValidator(250), MaxValueValidator(5000)])
    categories = models.JSONField(default=list)
    requested_stops = models.PositiveSmallIntegerField(default=5, validators=[MinValueValidator(1), MaxValueValidator(10)])
    # Filled by adventure generation; NULL distinguishes an ungenerated record.
    search_area = models.PolygonField(srid=2157, spatial_index=True, null=True, blank=True, validators=[validate_geometry])
    path = models.LineStringField(srid=2157, spatial_index=True, null=True, blank=True, validators=[validate_geometry])
    # A database default also keeps older running releases able to insert quests.
    # Empty for legacy/distance quests; immutable generation-time estimates and provider geometry.
    planning = models.JSONField(default=dict, db_default={}, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(radius_m__gte=250, radius_m__lte=5000), name="adventure_radius_range"),
            models.CheckConstraint(condition=models.Q(requested_stops__gte=1, requested_stops__lte=10), name="adventure_stop_count_range"),
        ]

    def clean(self):
        # JSONField alone does not enforce supported, distinct category values.
        super().clean()
        if (not isinstance(self.categories, list) or not self.categories
                or any(not isinstance(item, str) or item not in Place.Category.values for item in self.categories)
                or len(set(self.categories)) != len(self.categories)):
            raise ValidationError({"categories": "Choose at least one distinct supported category."})

    def __str__(self):
        return self.title


class AdventureStop(models.Model):
    # Quest deletion removes its stops; referenced source places remain protected.
    adventure = models.ForeignKey(Adventure, on_delete=models.CASCADE, related_name="stops")
    place = models.ForeignKey(Place, on_delete=models.PROTECT, related_name="adventure_stops")
    position = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    distance_from_start_m = models.FloatField(validators=[MinValueValidator(0)])
    distance_from_previous_m = models.FloatField(validators=[MinValueValidator(0)])
    visited_at = models.DateTimeField(null=True, blank=True)
    # Current stop's visit method, not a stored GPS fix. Undo/regeneration resets it.
    gps_checked_in_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["position"]
        # Enforce one destination per quest and one stop at each sequence position.
        constraints = [
            models.UniqueConstraint(fields=["adventure", "position"], name="stop_position_unique"),
            models.UniqueConstraint(fields=["adventure", "place"], name="stop_place_unique"),
            models.CheckConstraint(condition=models.Q(position__gte=1), name="stop_position_positive"),
            models.CheckConstraint(condition=models.Q(distance_from_start_m__gte=0, distance_from_previous_m__gte=0), name="stop_distances_nonnegative"),
        ]

# rewards storage
class GuestRewards(models.Model):
    """One lockable reward identity per existing guest UUID; not a login account."""
    owner_uuid = models.UUIDField(primary_key=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)


class GPSDiscovery(models.Model):
    """Permanent first GPS reward for an attraction, independent of quest progress."""
    guest = models.ForeignKey(GuestRewards, on_delete=models.CASCADE, related_name="discoveries")
    # Protect rewarded attractions so deleting/reimporting cannot erase reward identity.
    place = models.ForeignKey(Place, on_delete=models.PROTECT, related_name="gps_discoveries")
    category = models.CharField(max_length=20, choices=Place.Category.choices)
    xp = models.PositiveSmallIntegerField(default=10)
    earned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["guest", "place"], name="guest_place_reward_unique")]


class AchievementUnlock(models.Model):
    """Persist one-time unlocks/bonuses even if a quest is undone or deleted."""
    class Code(models.TextChoices):
        FIRST_STEPS = "first_steps", "First Steps"
        DUBLIN_EXPLORER = "dublin_explorer", "Dublin Explorer"
        ART_HUNTER = "art_hunter", "Art Hunter"
        QUEST_COMPLETE = "quest_complete", "Quest Complete"

    guest = models.ForeignKey(GuestRewards, on_delete=models.CASCADE, related_name="achievements")
    code = models.CharField(max_length=24, choices=Code.choices)
    xp = models.PositiveSmallIntegerField(default=0)
    unlocked_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["guest", "code"], name="guest_achievement_unique")]
