"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { ParkingSpot, Booking } from "@/types";
import { fetchSpots, fetchActiveBookings, endBooking, fetchNearestSpots } from "@/lib/api";
import Navbar from "@/components/Navbar";
import SpotCard from "@/components/SpotCard";
import BookingModal from "@/components/BookingModal";
import ActiveSessions from "@/components/ActiveSessions";
import { AlertCircle, CheckCircle2, ChevronDown, Compass, Disc, LocateFixed, MapPin } from "lucide-react";

const ParkingMap = dynamic(() => import("@/components/ParkingMap"), {
  ssr: false,
  loading: () => (
    <div className="w-full h-full min-h-[460px] bg-[#EEF2F6] flex items-center justify-center text-slate-500">
      <div className="flex flex-col items-center gap-2">
        <div className="w-8 h-8 border-4 border-[#1C4178] border-t-transparent rounded-full animate-spin" />
        <span className="text-sm font-semibold">Loading Live Map...</span>
      </div>
    </div>
  ),
});

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

const CITY_ANCHORS: Record<string, { lat: number; lng: number }> = {
  All: { lat: 22.7196, lng: 75.8577 },
  Indore: { lat: 22.7196, lng: 75.8577 },
  Chandigarh: { lat: 30.7398, lng: 76.7827 },
  Goa: { lat: 15.4989, lng: 73.8278 },
};

function calcDistanceKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const R = 6371;
  const dLat = ((lat2 - lat1) * Math.PI) / 180;
  const dLon = ((lon2 - lon1) * Math.PI) / 180;
  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos((lat1 * Math.PI) / 180) * Math.cos((lat2 * Math.PI) / 180) * Math.sin(dLon / 2) * Math.sin(dLon / 2);
  return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

export default function Home() {
  const [spots, setSpots] = useState<ParkingSpot[]>([]);
  const [activeBookings, setActiveBookings] = useState<Booking[]>([]);
  const [selectedCity, setSelectedCity] = useState<string>("All");
  const [cityQuery, setCityQuery] = useState<string>("");
  const [landmarkQuery, setLandmarkQuery] = useState<string>("");
  const [vehicleFilter, setVehicleFilter] = useState<"all" | "car" | "bike">("all");
  const [sortBy, setSortBy] = useState<"closest" | "availability" | "price">("closest");
  const [selectedSpot, setSelectedSpot] = useState<ParkingSpot | null>(null);
  const [bookingSpot, setBookingSpot] = useState<ParkingSpot | null>(null);
  const [loading, setLoading] = useState(true);
  const [notification, setNotification] = useState<string | null>(null);
  const [userLocation, setUserLocation] = useState<{ lat: number; lng: number } | null>(null);
  const [nearbySpots, setNearbySpots] = useState<ParkingSpot[]>([]);
  const [locating, setLocating] = useState(false);
  const [locationError, setLocationError] = useState<string | null>(null);
  const [cityDropdownOpen, setCityDropdownOpen] = useState(false);
  const [cityDropdownShowAll, setCityDropdownShowAll] = useState(true);
  const cityBoxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleOutsideClick = (event: MouseEvent) => {
      if (cityBoxRef.current && !cityBoxRef.current.contains(event.target as Node)) {
        setCityDropdownOpen(false);
      }
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setCityDropdownOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutsideClick);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleOutsideClick);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  const loadNearby = useCallback(
    async (lat: number, lng: number, veh: "all" | "car" | "bike") => {
      try {
        const res = await fetchNearestSpots(lat, lng, veh, 3);
        setNearbySpots(res);
      } catch (_) {}
    },
    []
  );

  const requestUserLocation = useCallback(
    (manual = false) => {
      if (typeof navigator === "undefined" || !navigator.geolocation) {
        if (manual) setLocationError("Geolocation is not supported in this browser.");
        return;
      }
      setLocating(true);
      setLocationError(null);
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          const coords = { lat: pos.coords.latitude, lng: pos.coords.longitude };
          setUserLocation(coords);
          setLocating(false);
          setSortBy("closest");
          loadNearby(coords.lat, coords.lng, vehicleFilter);
          if (manual) {
            setNotification("Location detected! Showing suggested nearby parking spots.");
            setTimeout(() => setNotification(null), 4000);
          }
        },
        (err) => {
          setLocating(false);
          if (manual || err.code === 1) {
            setLocationError("Allow browser location to suggest nearby parking.");
          }
        },
        { enableHighAccuracy: true, timeout: 9000, maximumAge: 60000 }
      );
    },
    [loadNearby, vehicleFilter]
  );

  const loadData = useCallback(async () => {
    try {
      const [spotsData, bookingsData] = await Promise.all([
        fetchSpots(selectedCity),
        fetchActiveBookings().catch(() => []),
      ]);
      setSpots(spotsData);
      setActiveBookings(bookingsData);
    } catch (err) {
      console.error("Error fetching data:", err);
    } finally {
      setLoading(false);
    }
  }, [selectedCity]);

  useEffect(() => {
    loadData();
    const interval = setInterval(loadData, 10000);
    return () => clearInterval(interval);
  }, [loadData]);

  useEffect(() => {
    requestUserLocation(false);
  }, [requestUserLocation]);

  useEffect(() => {
    if (userLocation) {
      loadNearby(userLocation.lat, userLocation.lng, vehicleFilter);
    }
  }, [userLocation, vehicleFilter, loadNearby]);

  const availableCityStats = useMemo(() => {
    const cityMap = new Map<string, { name: string; spotsCount: number; openSlots: number }>();
    let totalOpen = 0;

    spots.forEach((spot) => {
      const cityName = (spot.city || "").trim();
      if (!cityName) return;
      const openSlots =
        spot.rule_type === "NO_PARKING"
          ? 0
          : Math.max(0, Number(spot.available_car_slots || 0) + Number(spot.available_bike_slots || 0));
      totalOpen += openSlots;
      const key = cityName.toLowerCase();
      const existing = cityMap.get(key);
      if (existing) {
        existing.spotsCount += 1;
        existing.openSlots += openSlots;
      } else {
        cityMap.set(key, { name: cityName, spotsCount: 1, openSlots });
      }
    });

    const cities = Array.from(cityMap.values()).sort((a, b) => a.name.localeCompare(b.name));
    return {
      cities,
      totalSpots: spots.length,
      totalOpen,
    };
  }, [spots]);

  const dropdownCities = useMemo(() => {
    const query = cityDropdownShowAll ? "" : cityQuery.trim().toLowerCase();
    if (!query || query === "all" || query === "all cities") {
      return availableCityStats.cities;
    }
    return availableCityStats.cities.filter((c) => c.name.toLowerCase().includes(query));
  }, [availableCityStats.cities, cityDropdownShowAll, cityQuery]);

  const handleCityInput = (val: string) => {
    setCityQuery(val);
    setCityDropdownShowAll(false);
    setCityDropdownOpen(true);
    const cleaned = val.trim().toLowerCase();
    if (!cleaned || cleaned === "all" || cleaned === "all cities") {
      setSelectedCity("All");
    } else {
      const matched = availableCityStats.cities.find((c) => c.name.toLowerCase() === cleaned);
      setSelectedCity(matched ? matched.name : "All");
    }
  };

  const selectCityFromDropdown = (city: string) => {
    if (city === "All") {
      setSelectedCity("All");
      setCityQuery("");
    } else {
      setSelectedCity(city);
      setCityQuery(city);
    }
    setSelectedSpot(null);
    setCityDropdownOpen(false);
  };

  const filteredSpots = useMemo(() => {
    const anchor = userLocation || CITY_ANCHORS[selectedCity] || CITY_ANCHORS.All;
    const citySearchLower = cityQuery.trim().toLowerCase();
    const landmarkLower = landmarkQuery.trim().toLowerCase();

    return spots
      .filter((spot) => {
        if (
          citySearchLower &&
          citySearchLower !== "all" &&
          citySearchLower !== "all cities" &&
          !spot.city.toLowerCase().includes(citySearchLower)
        ) {
          return false;
        }
        if (vehicleFilter === "car" && spot.rule_type !== "NO_PARKING" && spot.total_car_slots <= 0) {
          return false;
        }
        if (vehicleFilter === "bike" && spot.rule_type !== "NO_PARKING" && spot.total_bike_slots <= 0) {
          return false;
        }
        if (landmarkLower) {
          const matchName = spot.name.toLowerCase().includes(landmarkLower);
          const matchCity = spot.city.toLowerCase().includes(landmarkLower);
          const matchAddr = spot.address ? spot.address.toLowerCase().includes(landmarkLower) : false;
          if (!matchName && !matchCity && !matchAddr) return false;
        }
        return true;
      })
      .sort((a, b) => {
        if (sortBy === "availability") {
          return b.available_car_slots + b.available_bike_slots - (a.available_car_slots + a.available_bike_slots);
        }
        if (sortBy === "price") {
          const aRestricted = a.rule_type === "NO_PARKING" ? 1 : 0;
          const bRestricted = b.rule_type === "NO_PARKING" ? 1 : 0;
          if (aRestricted !== bRestricted) return aRestricted - bRestricted;
          return Number(a.price_per_hour) - Number(b.price_per_hour);
        }
        const dA = calcDistanceKm(anchor.lat, anchor.lng, a.latitude, a.longitude);
        const dB = calcDistanceKm(anchor.lat, anchor.lng, b.latitude, b.longitude);
        return dA - dB;
      });
  }, [spots, selectedCity, cityQuery, landmarkQuery, vehicleFilter, sortBy, userLocation]);

  const handleEndBooking = async (bookingId: number) => {
    try {
      await endBooking(bookingId);
      setNotification(`Parking session #${bookingId} successfully ended. Spot slot freed!`);
      loadData();
      setTimeout(() => setNotification(null), 4000);
    } catch (err: unknown) {
      alert(`Could not end session: ${err instanceof Error ? err.message : "Error"}`);
    }
  };

  const handleBookingSuccess = (bookingId: number) => {
    setNotification(`Booking #${bookingId} confirmed! Slot reserved.`);
    loadData();
    setTimeout(() => setNotification(null), 4000);
  };

  const handleFindNearest = async (spot: ParkingSpot) => {
    try {
      const targetVehicle = vehicleFilter === "bike" ? "bike" : "car";
      const nearest = await fetchNearestSpots(spot.latitude, spot.longitude, targetVehicle, 3);
      if (nearest.length > 0) {
        setSelectedSpot(nearest[0]);
        setNotification(`Found nearest open alternative: ${nearest[0].name} (${nearest[0].city})`);
        setTimeout(() => setNotification(null), 5000);
      } else {
        alert("No alternate open spots found nearby.");
      }
    } catch (err: unknown) {
      alert(`Nearest search failed: ${err instanceof Error ? err.message : "Error"}`);
    }
  };

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setCityDropdownOpen(false);
    setSelectedSpot(filteredSpots[0] || null);
  };

  return (
    <div className="min-h-screen flex flex-col bg-white text-[#111827]">
      <Navbar
        selectedCity={selectedCity}
        onSelectCity={(city) => {
          setSelectedCity(city);
          setCityQuery(city === "All" ? "" : city);
          setSelectedSpot(null);
        }}
        availableCities={
          availableCityStats.cities.length > 0
            ? availableCityStats.cities.map((c) => c.name)
            : ["Indore", "Chandigarh", "Goa"]
        }
        totalSpots={spots.length}
      />

      {/* Search & Filter Row */}
      <section className="w-full bg-white border-b border-[#E5E7EB]">
        <form
          onSubmit={handleSearchSubmit}
          className="max-w-[1440px] mx-auto w-full px-4 sm:px-6 py-3 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-3 items-center"
        >
          <div
            ref={cityBoxRef}
            className="relative lg:col-span-4 flex items-center h-11 sm:h-12 bg-white border border-[#E2E8F0] rounded-xl pl-3.5 pr-1.5 focus-within:border-[#111827] focus-within:ring-2 focus-within:ring-[#FFCA20]/50"
          >
            <MapPin className="w-4 h-4 text-slate-500 shrink-0 mr-2" />
            <input
              type="text"
              autoComplete="off"
              value={cityQuery}
              onFocus={() => {
                setCityDropdownShowAll(true);
                setCityDropdownOpen(true);
              }}
              onClick={() => {
                setCityDropdownShowAll(true);
                setCityDropdownOpen(true);
              }}
              onChange={(e) => handleCityInput(e.target.value)}
              placeholder={
                availableCityStats.cities.length > 0
                  ? `e.g. ${availableCityStats.cities.map((c) => c.name).join(", ")}`
                  : "Select available city..."
              }
              aria-expanded={cityDropdownOpen}
              aria-haspopup="listbox"
              aria-controls="nextCityDropdownMenu"
              className="w-full min-w-0 bg-transparent text-xs sm:text-sm font-medium text-[#111827] placeholder:text-slate-400 focus:outline-none pr-1"
            />
            <button
              type="button"
              onClick={() => {
                setCityDropdownShowAll(true);
                setCityDropdownOpen((prev) => !prev);
              }}
              aria-label="Show available cities"
              aria-expanded={cityDropdownOpen}
              className="shrink-0 p-1.5 mr-1 rounded-lg text-slate-500 hover:text-[#111827] hover:bg-slate-100 transition-colors"
            >
              <ChevronDown
                className={`w-4 h-4 transition-transform duration-150 ${cityDropdownOpen ? "rotate-180" : ""}`}
              />
            </button>
            <button
              type="button"
              onClick={() => requestUserLocation(true)}
              className="shrink-0 inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-[#FFF8DC] hover:bg-[#FFCA20] text-[#111827] border border-[#FFCA20] text-[11px] font-extrabold transition-colors whitespace-nowrap"
            >
              <LocateFixed className="w-3.5 h-3.5 text-[#1C4178]" />
              <span>{locating ? "Locating..." : userLocation ? "GPS Active" : "Near Me"}</span>
            </button>

            {cityDropdownOpen && (
              <div
                id="nextCityDropdownMenu"
                role="listbox"
                aria-label="Available cities"
                className="absolute left-0 right-0 top-[calc(100%+6px)] z-[1100] bg-white border border-[#E2E8F0] rounded-2xl shadow-[0_14px_34px_rgba(15,23,42,0.12)] overflow-hidden"
              >
                <div className="px-3.5 py-2 bg-[#F8FAFC] border-b border-[#E5E7EB] flex items-center justify-between text-[11px] font-bold uppercase tracking-wider text-slate-500">
                  <span>Available Cities</span>
                  <span className="text-[#1C4178]">
                    {availableCityStats.cities.length}{" "}
                    {availableCityStats.cities.length === 1 ? "city" : "cities"}
                  </span>
                </div>
                <div className="max-h-64 overflow-y-auto py-1.5">
                  <button
                    type="button"
                    role="option"
                    aria-selected={selectedCity === "All" && !cityQuery.trim()}
                    onMouseDown={(e) => {
                      e.preventDefault();
                      selectCityFromDropdown("All");
                    }}
                    className={`w-full px-3.5 py-2.5 flex items-center justify-between text-left transition-colors ${
                      selectedCity === "All" && !cityQuery.trim()
                        ? "bg-[#FFF8DC]/80 text-[#111827]"
                        : "hover:bg-slate-50 text-[#111827]"
                    }`}
                  >
                    <div>
                      <div className="text-xs sm:text-sm font-bold">All Cities</div>
                      <div className="text-[11px] text-slate-500">Show every parking zone</div>
                    </div>
                    <div className="flex items-center gap-1.5 text-[11px] font-bold">
                      <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700">
                        {availableCityStats.totalSpots}{" "}
                        {availableCityStats.totalSpots === 1 ? "zone" : "zones"}
                      </span>
                      <span className="px-2 py-0.5 rounded-full bg-[#DCFCE7] text-[#15803D]">
                        {availableCityStats.totalOpen} free
                      </span>
                    </div>
                  </button>

                  {dropdownCities.length > 0 ? (
                    dropdownCities.map((city) => {
                      const isActive =
                        selectedCity.toLowerCase() === city.name.toLowerCase() ||
                        cityQuery.trim().toLowerCase() === city.name.toLowerCase();
                      return (
                        <button
                          key={city.name}
                          type="button"
                          role="option"
                          aria-selected={isActive}
                          onMouseDown={(e) => {
                            e.preventDefault();
                            selectCityFromDropdown(city.name);
                          }}
                          className={`w-full px-3.5 py-2.5 flex items-center justify-between text-left border-t border-slate-100 transition-colors ${
                            isActive ? "bg-[#FFF8DC]/80 text-[#111827]" : "hover:bg-slate-50 text-[#111827]"
                          }`}
                        >
                          <div className="flex items-center gap-2 min-w-0">
                            <MapPin className="w-3.5 h-3.5 text-[#1C4178] shrink-0" />
                            <div className="min-w-0">
                              <div className="text-xs sm:text-sm font-bold truncate">{city.name}</div>
                              <div className="text-[11px] text-slate-500">Available for booking</div>
                            </div>
                          </div>
                          <div className="flex items-center gap-1.5 text-[11px] font-bold shrink-0">
                            <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700">
                              {city.spotsCount} {city.spotsCount === 1 ? "zone" : "zones"}
                            </span>
                            <span className="px-2 py-0.5 rounded-full bg-[#DCFCE7] text-[#15803D]">
                              {city.openSlots} free
                            </span>
                          </div>
                        </button>
                      );
                    })
                  ) : (
                    <div className="px-3.5 py-4 text-center text-xs text-slate-500">
                      {loading ? (
                        "Loading available cities..."
                      ) : cityQuery.trim() ? (
                        <div className="space-y-2">
                          <div>No available cities match &ldquo;{cityQuery.trim()}&rdquo;.</div>
                          <button
                            type="button"
                            onMouseDown={(e) => {
                              e.preventDefault();
                              selectCityFromDropdown("All");
                            }}
                            className="inline-flex items-center px-2.5 py-1 rounded-lg bg-[#FFF8DC] border border-[#FFCA20] text-[#111827] font-bold"
                          >
                            Show all available cities
                          </button>
                        </div>
                      ) : (
                        "No cities available right now."
                      )}
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>

          <div className="lg:col-span-4 flex items-center h-11 sm:h-12 bg-white border border-[#E2E8F0] rounded-xl px-3.5 focus-within:border-[#111827] focus-within:ring-2 focus-within:ring-[#FFCA20]/50">
            <Disc className="w-4 h-4 text-slate-500 shrink-0 mr-2.5" />
            <input
              type="text"
              value={landmarkQuery}
              onChange={(e) => setLandmarkQuery(e.target.value)}
              placeholder="Landmark or Parking Zone"
              className="w-full bg-transparent text-xs sm:text-sm font-medium text-[#111827] placeholder:text-slate-400 focus:outline-none"
            />
          </div>

          <div className="lg:col-span-2 flex flex-col justify-center h-11 sm:h-12 bg-white border border-[#E2E8F0] rounded-xl px-3.5 relative focus-within:border-[#111827] focus-within:ring-2 focus-within:ring-[#FFCA20]/50">
            <label htmlFor="nextVehicleSelect" className="text-[10px] font-medium text-slate-500 leading-none mb-0.5">
              Vehicle Type
            </label>
            <div className="relative flex items-center">
              <select
                id="nextVehicleSelect"
                value={vehicleFilter}
                onChange={(e) => setVehicleFilter(e.target.value as "all" | "car" | "bike")}
                className="w-full appearance-none bg-transparent text-xs sm:text-[13px] font-bold text-[#111827] pr-5 focus:outline-none cursor-pointer"
              >
                <option value="all">2W Bike / 4W Car</option>
                <option value="car">4W Car Only</option>
                <option value="bike">2W Bike Only</option>
              </select>
              <ChevronDown className="w-4 h-4 text-slate-600 absolute right-0 pointer-events-none" />
            </div>
          </div>

          <div className="lg:col-span-2">
            <button
              type="submit"
              className="w-full h-11 sm:h-12 bg-[#FFCA20] hover:bg-[#F2BC10] active:scale-[0.99] text-[#111827] font-bold text-sm rounded-xl shadow-sm transition-all"
            >
              Search
            </button>
          </div>
        </form>
      </section>

      {notification && (
        <div className="bg-emerald-600 text-white px-4 py-2.5 text-xs sm:text-sm font-semibold flex items-center justify-between">
          <div className="flex items-center gap-2 max-w-[1440px] mx-auto w-full px-2">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span className="flex-1">{notification}</span>
            <button onClick={() => setNotification(null)} className="text-emerald-100 hover:text-white font-bold text-xs">
              Dismiss
            </button>
          </div>
        </div>
      )}

      {activeBookings.length > 0 && (
        <div className="max-w-[1440px] w-full mx-auto px-4 sm:px-6 pt-3">
          <ActiveSessions bookings={activeBookings} onEndBooking={handleEndBooking} />
        </div>
      )}

      {/* Split Workspace: Left Cards, Right Full-Bleed Map */}
      <main className="flex-1 flex flex-col lg:flex-row w-full max-w-[1440px] mx-auto overflow-hidden">
        <aside className="w-full lg:w-[375px] xl:w-[400px] shrink-0 bg-white border-b lg:border-b-0 lg:border-r border-[#E5E7EB] flex flex-col lg:h-[calc(100vh-134px)] min-h-[380px]">
          <div className="grid grid-cols-3 border-b border-[#E5E7EB] bg-white shrink-0 px-2">
            <button
              type="button"
              onClick={() => setSortBy("closest")}
              className={`py-3 text-xs sm:text-[13px] border-b-2 transition-colors text-center ${
                sortBy === "closest"
                  ? "font-bold text-emerald-600 border-emerald-600"
                  : "font-semibold text-[#1E2025] hover:text-[#111827] border-transparent"
              }`}
            >
              Closest
            </button>
            <button
              type="button"
              onClick={() => setSortBy("availability")}
              className={`py-3 text-xs sm:text-[13px] border-b-2 transition-colors text-center ${
                sortBy === "availability"
                  ? "font-bold text-emerald-600 border-emerald-600"
                  : "font-semibold text-[#1E2025] hover:text-[#111827] border-transparent"
              }`}
            >
              Most Free
            </button>
            <button
              type="button"
              onClick={() => setSortBy("price")}
              className={`py-3 text-xs sm:text-[13px] border-b-2 transition-colors text-center ${
                sortBy === "price"
                  ? "font-bold text-emerald-600 border-emerald-600"
                  : "font-semibold text-[#1E2025] hover:text-[#111827] border-transparent"
              }`}
            >
              Cheapest
            </button>
          </div>

          <div className="flex-1 overflow-y-auto bg-[#FAFBFC]">
            <div className="border-b border-[#E5E7EB] bg-[#FFFDF3] px-3 sm:px-4 py-2.5">
            {userLocation && nearbySpots.length > 0 ? (
              <div className="space-y-1.5">
                <div className="flex items-center justify-between text-[11px] font-black uppercase tracking-wider text-[#1C4178]">
                  <span className="flex items-center gap-1.5">
                    <Compass className="w-3.5 h-3.5 text-[#FFCA20]" /> Suggested Nearby
                  </span>
                  <span className="text-[10px] font-mono text-emerald-700">GPS Active</span>
                </div>
                {nearbySpots.slice(0, 3).map((s, idx) => (
                  <button
                    key={s.id}
                    type="button"
                    onClick={() => setSelectedSpot(s)}
                    className={`w-full text-left px-2.5 py-1.5 rounded-lg border transition-colors flex items-center justify-between gap-2 ${
                      idx === 0
                        ? "bg-[#FFF8DC] border-[#FFCA20]"
                        : "bg-white border-slate-200 hover:border-[#FFCA20]"
                    }`}
                  >
                    <span className="text-xs font-bold text-[#111827] truncate">
                      #{idx + 1} {s.name}
                    </span>
                    <span className="text-[10px] font-mono font-bold text-emerald-700 shrink-0">
                      {s.distance_km != null ? `${s.distance_km} km` : s.city}
                    </span>
                  </button>
                ))}
              </div>
            ) : (
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] text-[#5A6270] truncate">
                  {locationError || "Share your location to suggest nearest open parking."}
                </span>
                <button
                  type="button"
                  onClick={() => requestUserLocation(true)}
                  className="shrink-0 px-2.5 py-1 rounded-lg bg-[#FFCA20] hover:bg-[#F2BC10] text-[#111827] text-[11px] font-extrabold"
                >
                  {locating ? "Locating..." : "Use My Location"}
                </button>
              </div>
            )}
            </div>

            <div className="p-3 sm:p-4 space-y-3">
            {loading ? (
              <div className="p-8 text-center bg-white rounded-xl border border-slate-200">
                <div className="w-6 h-6 border-2 border-[#1C4178] border-t-transparent rounded-full animate-spin mx-auto mb-2" />
                <span className="text-xs text-slate-500">Loading parking zones...</span>
              </div>
            ) : filteredSpots.length === 0 ? (
              <div className="p-8 text-center bg-white rounded-xl border border-slate-200">
                <AlertCircle className="w-7 h-7 text-slate-400 mx-auto mb-2" />
                <p className="text-xs font-semibold text-slate-600">No parking spots found.</p>
              </div>
            ) : (
              filteredSpots.map((spot, idx) => (
                <SpotCard
                  key={spot.id}
                  spot={spot}
                  vehicleType={vehicleFilter}
                  isSelected={selectedSpot ? selectedSpot.id === spot.id : idx === 0}
                  onSelect={(s) => setSelectedSpot(s)}
                  onBook={(s) => setBookingSpot(s)}
                  onFindNearest={handleFindNearest}
                />
              ))
            )}
            </div>
          </div>
        </aside>

        <section className="flex-1 relative min-h-[460px] lg:h-[calc(100vh-134px)]">
          <ParkingMap
            spots={filteredSpots}
            selectedSpot={selectedSpot}
            onSelectSpot={(spot) => setSelectedSpot(spot)}
            onBookSpot={(spot) => setBookingSpot(spot)}
          />
        </section>
      </main>

      <BookingModal
        spot={bookingSpot}
        isOpen={!!bookingSpot}
        onClose={() => setBookingSpot(null)}
        onSuccess={handleBookingSuccess}
        apiBaseUrl={API_BASE_URL}
      />
    </div>
  );
}
