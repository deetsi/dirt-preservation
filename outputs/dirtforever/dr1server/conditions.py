"""Explicit database-to-wire conversion, from analyzed DR1 switch tables.

Static verification is not in-game validation of every weather/stage pairing.
CountryDBID is deliberately NOT converted using the region enum function.
"""

# weather_types.id -> wire WeatherId. 6daaaf / jump table6dae10.
WEATHER = {1: 1, 2: 2, 8: 4, 4: 6, 9: 7, 6: 8, 7: 9}
# track_lighting_types.id -> track_lighting_condition.id / wire TimeOfDayId.
# Extracted type->condition relation, checked against6dab03 /6dae34.
LIGHTING = {1: 2, 2: 3, 3: 4, 4: 5, 6: 6, 5: 7}
# track_model.region -> native location enum, switch440330.
REGIONS = {
    2: 0,
    3: 1,
    4: 2,
    5: 3,
    6: 4,
    7: 13,
    8: 14,
    9: 5,
    10: 6,
    11: 7,
    12: 8,
    13: 9,
    14: 10,
    15: 11,
}


def event_conditions(weather_db_id, lighting_type_id):
    if type(weather_db_id) is not int or type(lighting_type_id) is not int:
        raise ValueError("Condition IDs must be integers")
    try:
        return {"WeatherId": WEATHER[weather_db_id], "TimeOfDayId": LIGHTING[lighting_type_id]}
    except KeyError as error:
        raise ValueError("Unmapped condition ID") from error
