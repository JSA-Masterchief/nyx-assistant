"""Browser, quick answers from the web, and weather."""
from __future__ import annotations

import urllib.parse
import webbrowser

import requests

from ..registry import ToolError
from ..safety import safe_url
from . import CTX

UA = {"User-Agent": "Cortana/1.0 (local desktop assistant)"}

WEATHER = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "foggy", 48: "foggy",
           51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain",
           65: "heavy rain", 66: "freezing rain", 67: "freezing rain", 71: "light snow", 73: "snow",
           75: "heavy snow", 77: "snow grains", 80: "rain showers", 81: "rain showers",
           82: "violent rain showers", 85: "snow showers", 86: "snow showers", 95: "thunderstorms",
           96: "thunderstorms with hail", 99: "thunderstorms with hail"}


def _get(url: str, **params) -> dict:
    r = requests.get(url, params=params, headers=UA, timeout=8)
    r.raise_for_status()
    return r.json()


def open_url(url: str) -> str:
    try:
        u = safe_url(url)
    except ValueError as e:
        raise ToolError(str(e))
    webbrowser.open(u)
    return f"Opened {u}."


def search_web(query: str) -> str:
    webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote_plus(query))
    return f"Searching for {query}."


def web_answer(query: str) -> str:
    try:
        d = _get("https://api.duckduckgo.com/", q=query, format="json", no_html=1, skip_disambig=1)
        if d.get("Answer"):
            return str(d["Answer"])
        if d.get("AbstractText"):
            return f"{d['AbstractText'][:1200]} (source: {d.get('AbstractSource', 'DuckDuckGo')})"
    except requests.RequestException:
        pass
    try:
        s = _get("https://en.wikipedia.org/w/api.php", action="query", list="search",
                 srsearch=query, format="json", srlimit=1)
        hits = s.get("query", {}).get("search", [])
        if hits:
            title = urllib.parse.quote(hits[0]["title"].replace(" ", "_"))
            summary = _get(f"https://en.wikipedia.org/api/rest_v1/page/summary/{title}")
            if summary.get("extract"):
                return f"{summary['extract'][:1200]} (source: Wikipedia, {hits[0]['title']})"
    except requests.RequestException as e:
        raise ToolError(f"I couldn't reach the web ({e.__class__.__name__})")
    return f"I didn't find a quick answer for {query}. I can open a web search instead."


def _locate(location: str) -> tuple[float, float, str]:
    place = location or (CTX.config.home_city if CTX.config else "")
    if place:
        g = _get("https://geocoding-api.open-meteo.com/v1/search", name=place, count=1)
        if not g.get("results"):
            raise ToolError(f"I couldn't find a place called {place}")
        r = g["results"][0]
        return r["latitude"], r["longitude"], ", ".join(x for x in (r["name"], r.get("country")) if x)
    ip = _get("https://ipapi.co/json/")
    if "latitude" not in ip:
        raise ToolError("tell me which city, or set CORTANA_CITY")
    return ip["latitude"], ip["longitude"], ip.get("city", "your area")


def get_weather(location: str = "") -> str:
    try:
        lat, lon, name = _locate(location)
        w = _get("https://api.open-meteo.com/v1/forecast", latitude=lat, longitude=lon, timezone="auto",
                 forecast_days=1,
                 current="temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
                 daily="temperature_2m_max,temperature_2m_min,precipitation_probability_max")
    except requests.RequestException as e:
        raise ToolError(f"the weather service didn't answer ({e.__class__.__name__})")
    c, d = w["current"], w["daily"]
    rain = d["precipitation_probability_max"][0]
    return (f"{name}: {WEATHER.get(c['weather_code'], 'unsettled')}, {c['temperature_2m']:.0f}°C "
            f"(feels {c['apparent_temperature']:.0f}°C), humidity {c['relative_humidity_2m']}%, "
            f"wind {c['wind_speed_10m']:.0f} km/h. Today {d['temperature_2m_min'][0]:.0f} to "
            f"{d['temperature_2m_max'][0]:.0f}°C" + (f", {rain}% chance of rain." if rain is not None else "."))
