# Copyright 2024 Simone Chemelli and contributors
# SPDX-License-Identifier: Apache-2.0

"""Metadata constants for Amazon devices."""

ALEXA_INFO_SKILLS = [
    "Alexa.Calendar.PlayToday",
    "Alexa.Calendar.PlayTomorrow",
    "Alexa.Calendar.PlayNext",
    "Alexa.Date.Play",
    "Alexa.Time.Play",
    "Alexa.News.NationalNews",
    "Alexa.FlashBriefing.Play",
    "Alexa.Traffic.Play",
    "Alexa.Weather.Play",
    "Alexa.CleanUp.Play",
    "Alexa.GoodMorning.Play",
    "Alexa.SingASong.Play",
    "Alexa.FunFact.Play",
    "Alexa.Joke.Play",
    "Alexa.TellStory.Play",
    "Alexa.ImHome.Play",
    "Alexa.GoodNight.Play",
]

SEQUENCE_BATCH_DELAY = 0.3  # seconds
VOLUME_BATCH_DELAY = 1.0  # seconds, longer window when a volume node is batched

VOLUME_MAX = 100
VOLUME_MIN = 0

MEDIA_SETTING_ENABLED = "ENABLED"
MEDIA_SETTING_SELECTED = "SELECTED"
# States in which a shuffle toggle is available (vs. DISABLED/HIDDEN).
SHUFFLE_STATES_ACTIVE = (MEDIA_SETTING_ENABLED, MEDIA_SETTING_SELECTED)
