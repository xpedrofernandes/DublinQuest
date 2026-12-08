# Validate quest inputs and serialize geometry, stops and derived progress for the map.
import math

from django.conf import settings
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from places.models import Place
from places.serializers import NearbyQuerySerializer, PlaceSerializer, WGS84GeometryField, reject_unknown
from .generation import SEQUENCE_NOTICE
from .models import Adventure, AdventureStop


class AdventureInputSerializer(serializers.Serializer):
    # Accept exploration criteria only; IDs, ownership and geometry are server-managed.
    planning_mode = serializers.ChoiceField(choices=["distance", "time"], default="distance")
    time_budget_minutes = serializers.ChoiceField(choices=[15, 30, 45, 60], required=False)
    title = serializers.CharField(max_length=120, default="Dublin adventure")
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lng = serializers.FloatField(min_value=-180, max_value=180)
    categories = serializers.ListField(child=serializers.ChoiceField(choices=Place.Category.choices), min_length=1, max_length=4)
    radius_m = serializers.IntegerField(min_value=250, max_value=5000, default=2000)
    stop_count = serializers.IntegerField(min_value=1, max_value=10, default=5)

    def to_internal_value(self, data):
        reject_unknown(data, self.fields)
        # Python booleans are numeric subclasses, but are not valid coordinates/counts.
        for key in ("lat", "lng", "radius_m", "stop_count", "time_budget_minutes"):
            if isinstance(data.get(key), bool):
                raise serializers.ValidationError({key: "Provide a number, not a boolean."})
        return super().to_internal_value(data)

    def validate_categories(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError("Choose distinct categories.")
        return sorted(value)

    def validate(self, attrs):
        if attrs["planning_mode"] == "time" and "time_budget_minutes" not in attrs:
            raise serializers.ValidationError({"time_budget_minutes": "Choose 15, 30, 45 or 60 minutes."})
        # Reuse the spatial API's finite/range/transformation checks.
        query = NearbyQuerySerializer(data={key: attrs[key] for key in ("lat", "lng", "radius_m")})
        query.is_valid(raise_exception=True)
        self.projected_start = query.origin()
        return attrs


class RegenerateSerializer(AdventureInputSerializer):
    # The view supplies saved defaults; confirmation protects existing progress.
    lat = serializers.FloatField(min_value=-90, max_value=90, required=False)
    lng = serializers.FloatField(min_value=-180, max_value=180, required=False)
    categories = serializers.ListField(child=serializers.ChoiceField(choices=Place.Category.choices), min_length=1, max_length=4, required=False)
    confirm_reset = serializers.BooleanField(default=False)


class RenameSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=120)

    def to_internal_value(self, data):
        reject_unknown(data, self.fields)
        return super().to_internal_value(data)


class StopProgressSerializer(serializers.Serializer):
    visited = serializers.BooleanField()

    def to_internal_value(self, data):
        reject_unknown(data, self.fields)
        return super().to_internal_value(data)


class CheckInSerializer(serializers.Serializer):
    """Validate a reported GPS fix; the server alone decides whether it is close enough."""
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lng = serializers.FloatField(min_value=-180, max_value=180)
    accuracy_m = serializers.FloatField(min_value=0)

    def to_internal_value(self, data):
        reject_unknown(data, self.fields)
        for key in self.fields:
            if isinstance(data.get(key), bool):
                raise serializers.ValidationError({key: "Provide a number, not a boolean."})
        return super().to_internal_value(data)

    def validate(self, attrs):
        if not all(math.isfinite(value) for value in attrs.values()):
            raise serializers.ValidationError("Coordinates and accuracy must be finite.")
        if attrs["accuracy_m"] > settings.CHECK_IN_MAX_ACCURACY_M:
            raise serializers.ValidationError({"accuracy_m": f"GPS accuracy must be {settings.CHECK_IN_MAX_ACCURACY_M:g} m or better. Wait for a better fix or mark visited manually."})
        query = NearbyQuerySerializer(data={key: attrs[key] for key in ("lat", "lng")})
        query.is_valid(raise_exception=True)
        self.projected_position = query.origin()
        return attrs


class AdventureStopSerializer(serializers.ModelSerializer):
    # Embed destination details so the browser can render cards and markers together.
    place = PlaceSerializer(read_only=True)
    visited = serializers.SerializerMethodField()
    gps_checked_in = serializers.SerializerMethodField()

    def get_visited(self, obj) -> bool:
        return obj.visited_at is not None

    def get_gps_checked_in(self, obj) -> bool:
        return obj.visited_at is not None and obj.gps_checked_in_at is not None

    class Meta:
        model = AdventureStop
        fields = ["id", "position", "place", "distance_from_start_m", "distance_from_previous_m", "visited", "visited_at", "gps_checked_in", "gps_checked_in_at"]


class ProgressSerializer(serializers.Serializer):
    visited = serializers.IntegerField()
    total = serializers.IntegerField()
    percent = serializers.FloatField()
    complete = serializers.BooleanField()

# Serialize the adventure into an API response; JavaScript renders it with Leaflet.
class AdventureSerializer(serializers.ModelSerializer):
    start = WGS84GeometryField("Point", read_only=True)
    search_area = WGS84GeometryField("Polygon", read_only=True)
    path = WGS84GeometryField("LineString", read_only=True)
    stops = AdventureStopSerializer(many=True, read_only=True)
    planning = serializers.SerializerMethodField()
    planning_mode = serializers.SerializerMethodField()
    progress = serializers.SerializerMethodField()
    warnings = serializers.SerializerMethodField()
    total_distance_m = serializers.SerializerMethodField()
    sequence_notice = serializers.SerializerMethodField()

    @extend_schema_field(ProgressSerializer)
    def get_progress(self, obj) -> dict:
        # Derive progress from stop timestamps; an empty quest is not complete.
        stops = list(obj.stops.all())
        visited = sum(stop.visited_at is not None for stop in stops)
        return {"visited": visited, "total": len(stops),
            "percent": round(100 * visited / len(stops), 2) if stops else 0,
            "complete": bool(stops) and visited == len(stops)}

    def get_planning(self, obj) -> dict:
        if not obj.planning:
            return {}
        stops = list(obj.stops.all())
        coordinates = list(obj.path.coords) if obj.path else []
        stale = len(coordinates) != len(stops) + 1 or any(
            abs(stop.place.point.x - xy[0]) > .001 or abs(stop.place.point.y - xy[1]) > .001
            for stop, xy in zip(stops, coordinates[1:]))
        # Staff edits must not turn a saved estimate into a claim about a new location.
        return {**obj.planning,
            'unused_s': max(0, obj.planning['time_budget_s'] - obj.planning['total_s']),
            'utilisation_percent': round(100 * obj.planning['total_s'] / obj.planning['time_budget_s'], 1),
            'stale': stale, 'route': None if stale else obj.planning.get('route')}

    def get_planning_mode(self, obj) -> str:
        return obj.planning.get("mode", "distance")

    def get_warnings(self, obj) -> list[str]:
        count = len(obj.stops.all())
        warnings = [f"Only {count} locations were selected within the planning constraints; {obj.requested_stops} were requested."] if count < obj.requested_stops else []
        if obj.planning.get('improvement_limited'):
            warnings.append('An optional improvement could not be checked; the saved itinerary was fully validated.')
        return warnings

    def get_total_distance_m(self, obj) -> float:
        # These are saved straight-line leg distances, not provider walking distance.
        return round(sum(stop.distance_from_previous_m for stop in obj.stops.all()), 2)

    def get_sequence_notice(self, obj) -> str:
        return SEQUENCE_NOTICE

    class Meta:
        model = Adventure
        fields = ["id", "title", "start", "radius_m", "categories", "requested_stops", "search_area", "path",
            "planning_mode", "planning", "stops", "progress", "warnings", "total_distance_m", "sequence_notice", "created_at", "updated_at"]


class CheckInMetadataSerializer(serializers.Serializer):
    recorded = serializers.BooleanField()
    distance_m = serializers.FloatField()
    accuracy_m = serializers.FloatField()
    radius_m = serializers.FloatField()
    detail = serializers.CharField()


class AchievementSerializer(serializers.Serializer):
    code = serializers.CharField()
    title = serializers.CharField()
    description = serializers.CharField()
    progress = serializers.IntegerField()
    target = serializers.IntegerField()
    xp_reward = serializers.IntegerField()
    unlocked = serializers.BooleanField()
    unlocked_at = serializers.DateTimeField(allow_null=True)


class RewardSummarySerializer(serializers.Serializer):
    total_xp = serializers.IntegerField()
    unique_gps_locations = serializers.IntegerField()
    public_art_locations = serializers.IntegerField()
    achievements = AchievementSerializer(many=True)


class CheckInRewardsSerializer(RewardSummarySerializer):
    xp_awarded = serializers.IntegerField()
    new_achievements = serializers.ListField(child=serializers.CharField())


class CheckInResultSerializer(serializers.Serializer):
    adventure = AdventureSerializer(read_only=True)
    check_in = CheckInMetadataSerializer(read_only=True)
    rewards = CheckInRewardsSerializer(read_only=True)


class SavedQuerySerializer(serializers.Serializer):
    page = serializers.IntegerField(required=False, min_value=1)
    page_size = serializers.IntegerField(required=False, min_value=1, max_value=50)
    search = serializers.CharField(required=False, max_length=100, allow_blank=False)


class SessionSerializer(serializers.Serializer):
    csrfToken = serializers.CharField()


class WalkingRouteSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["available", "unavailable"])
    detail = serializers.CharField(required=False)
    route = serializers.JSONField(required=False)
    distance_m = serializers.FloatField(required=False)
    duration_s = serializers.FloatField(required=False)
    # Vertex indices split the returned walking line without rerouting on visits.
    way_points = serializers.ListField(child=serializers.IntegerField(min_value=0), required=False)
    waypoints = serializers.ListField(child=serializers.DictField(), required=False)
    warnings = serializers.ListField(child=serializers.CharField(), required=False)
    notice = serializers.CharField(required=False)
    attribution = serializers.CharField(required=False)
