"""Award small, permanent guest rewards only after the existing spatial validation."""
from django.db import transaction
from django.db.models import Count, Q, Sum

from .models import AchievementUnlock, GPSDiscovery, GuestRewards

DISCOVERY_XP = 10
# Targets describe unique GPS-rewarded Place records, not checkbox taps or GPS proof.
ACHIEVEMENTS = (
    ("first_steps", "First Steps", "GPS-check in at your first unique location.", 1, 0),
    ("dublin_explorer", "Dublin Explorer", "GPS-check in at 10 unique locations.", 10, 0),
    ("art_hunter", "Art Hunter", "GPS-check in at 5 unique public artworks.", 5, 0),
    ("quest_complete", "Quest Complete", "GPS-check in at every stop of one quest.", 1, 25),
)


def reward_summary(owner):
    discoveries = GPSDiscovery.objects.filter(guest_id=owner)
    counts = discoveries.aggregate(unique=Count("pk"), art=Count("pk", filter=Q(category="public_art")),
        xp=Sum("xp", default=0))
    unlocks = {row.code: row for row in AchievementUnlock.objects.filter(guest_id=owner)}
    progress = {"first_steps": counts["unique"], "dublin_explorer": counts["unique"],
        "art_hunter": counts["art"], "quest_complete": int("quest_complete" in unlocks)}
    return {"total_xp": counts["xp"] + sum(row.xp for row in unlocks.values()),
        "unique_gps_locations": counts["unique"], "public_art_locations": counts["art"],
        "achievements": [{"code": code, "title": title, "description": description,
            "progress": min(progress[code], target), "target": target, "xp_reward": xp,
            "unlocked": code in unlocks, "unlocked_at": unlocks[code].unlocked_at if code in unlocks else None}
            for code, title, description, target, xp in ACHIEVEMENTS]}


@transaction.atomic
def award_check_in(adventure, stop):
    # awarding rewards
    # The caller locks the adventure first. Lock this guest as well so check-ins
    # in DIFFERENT adventures cannot race on thresholds or first-completion bonus.
    GuestRewards.objects.get_or_create(owner_uuid=adventure.owner_uuid)
    guest = GuestRewards.objects.select_for_update().get(pk=adventure.owner_uuid)
    _, created = GPSDiscovery.objects.get_or_create(guest=guest, place=stop.place,
        defaults={"category": stop.place.category, "xp": DISCOVERY_XP})
    xp_awarded = DISCOVERY_XP if created else 0
    summary = reward_summary(guest.pk)
    complete = adventure.stops.exists() and not adventure.stops.filter(
        Q(visited_at__isnull=True) | Q(gps_checked_in_at__isnull=True)).exists()
    new_achievements = []
    for code, _, _, target, xp in ACHIEVEMENTS:
        progress = next(item["progress"] for item in summary["achievements"] if item["code"] == code)
        if (complete if code == "quest_complete" else progress >= target):
            _, unlocked = AchievementUnlock.objects.get_or_create(guest=guest, code=code, defaults={"xp": xp})
            if unlocked:
                new_achievements.append(code)
                xp_awarded += xp
    return {**reward_summary(guest.pk), "xp_awarded": xp_awarded, "new_achievements": new_achievements}
