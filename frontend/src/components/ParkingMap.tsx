"use client";

import React, { useEffect, useRef, useState } from "react";
import { ParkingSpot } from "../types";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { Map as MapIcon, Minus, Plus, Satellite } from "lucide-react";

interface ParkingMapProps {
  spots: ParkingSpot[];
  selectedSpot: ParkingSpot | null;
  onSelectSpot: (spot: ParkingSpot) => void;
  onBookSpot: (spot: ParkingSpot) => void;
}

export default function ParkingMap({ spots, selectedSpot, onSelectSpot }: ParkingMapProps) {
  const mapContainerRef = useRef<HTMLDivElement>(null);
  const mapInstanceRef = useRef<L.Map | null>(null);
  const tileLayerRef = useRef<L.TileLayer | null>(null);
  const markersLayerRef = useRef<L.LayerGroup | null>(null);
  const markersRef = useRef<{ [key: number]: L.Marker }>({});
  const selectedSpotRef = useRef<ParkingSpot | null>(selectedSpot);
  const entriesRef = useRef<Array<{ spot: ParkingSpot; marker: L.Marker; priority: number; lastSelected: boolean }>>([]);
  const [mapMode, setMapMode] = useState<"street" | "satellite">("street");

  selectedSpotRef.current = selectedSpot;

  const getPillStyle = (spot: ParkingSpot, isSelected: boolean) => {
    const ruleType = (spot.rule_type || "ALLOWED").toUpperCase();
    const price = Number(spot.price_per_hour) || 0;
    const label =
      ruleType === "NO_PARKING" ? "NO PARK" : price > 0 ? `₹${price}/hr` : spot.is_paid ? "PAID" : "FREE";

    if (isSelected) {
      return { bgColor: "#FFCA20", textColor: "#111827", label };
    }
    if (ruleType === "NO_PARKING") {
      return { bgColor: "#E11D48", textColor: "#FFFFFF", label };
    }
    if (price > 0 || spot.is_paid) {
      return { bgColor: "#1C4178", textColor: "#FFFFFF", label };
    }
    return { bgColor: "#16A34A", textColor: "#FFFFFF", label };
  };

  const createCustomIcon = (spot: ParkingSpot, isSelected: boolean) => {
    const { bgColor, textColor, label } = getPillStyle(spot, isSelected);
    const ringStyle = isSelected
      ? "box-shadow: 0 0 0 2px #ffffff, 0 6px 14px rgba(15,23,42,0.26); transform: scale(1.1);"
      : "box-shadow: 0 3px 8px rgba(15,23,42,0.22);";

    const html = `
      <div style="
        position: relative;
        display: inline-flex;
        flex-direction: column;
        align-items: center;
        width: max-content;
        transform: translate(-50%, -100%);
        cursor: pointer;
        user-select: none;
      ">
        <div style="
          background-color: ${bgColor};
          color: ${textColor};
          padding: 5px 11px;
          border-radius: 9999px;
          border: 1.5px solid #ffffff;
          font-weight: 800;
          font-size: 11px;
          line-height: 1.15;
          white-space: nowrap;
          ${ringStyle}
        ">${label}</div>
        <div style="
          width: 0;
          height: 0;
          border-left: 5px solid transparent;
          border-right: 5px solid transparent;
          border-top: 6px solid ${bgColor};
          margin-top: -1px;
        "></div>
      </div>
    `;

    return L.divIcon({
      html,
      className: "custom-park-pin",
      iconSize: [0, 0],
      iconAnchor: [0, 0],
      popupAnchor: [0, -28],
    });
  };

  const updateVisibleMarkers = () => {
    const map = mapInstanceRef.current;
    const layerGroup = markersLayerRef.current;
    if (!map || !layerGroup) return;

    const zoom = map.getZoom();
    const size = map.getSize();
    const halfW = zoom >= 14 ? 32 : 38;
    const height = zoom >= 14 ? 28 : 34;
    const currentSelectedId = selectedSpotRef.current?.id ?? null;
    const placedBoxes: Array<{ left: number; right: number; top: number; bottom: number }> = [];

    const ordered = [...entriesRef.current].sort((a, b) => {
      const aSel = a.spot.id === currentSelectedId ? 1 : 0;
      const bSel = b.spot.id === currentSelectedId ? 1 : 0;
      if (aSel !== bSel) return bSel - aSel;
      return b.priority - a.priority;
    });

    ordered.forEach((entry) => {
      const isSel = entry.spot.id === currentSelectedId;
      const pt = map.latLngToContainerPoint([entry.spot.latitude, entry.spot.longitude]);
      const inView = isSel || (pt.x >= -80 && pt.y >= -80 && pt.x <= size.x + 80 && pt.y <= size.y + 80);

      let shouldShow = false;
      if (inView) {
        const box = { left: pt.x - halfW, right: pt.x + halfW, top: pt.y - height, bottom: pt.y + 4 };
        const overlaps =
          !isSel &&
          placedBoxes.some((b) => box.left < b.right && box.right > b.left && box.top < b.bottom && box.bottom > b.top);
        if (!overlaps) {
          placedBoxes.push(box);
          shouldShow = true;
        }
      }

      if (shouldShow) {
        if (entry.lastSelected !== isSel) {
          entry.marker.setIcon(createCustomIcon(entry.spot, isSel));
          entry.lastSelected = isSel;
        }
        entry.marker.setZIndexOffset(isSel ? 1000 : entry.priority >= 1000 ? 500 : 0);
        if (!layerGroup.hasLayer(entry.marker)) {
          layerGroup.addLayer(entry.marker);
        }
      } else if (layerGroup.hasLayer(entry.marker)) {
        layerGroup.removeLayer(entry.marker);
      }
    });
  };

  useEffect(() => {
    if (!mapContainerRef.current) return;

    if (!mapInstanceRef.current) {
      const map = L.map(mapContainerRef.current, {
        center: [22.7196, 75.8577],
        zoom: 12,
        zoomControl: false,
      });

      tileLayerRef.current = L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
        maxZoom: 19,
      }).addTo(map);

      markersLayerRef.current = L.layerGroup().addTo(map);
      map.on("zoomend moveend", updateVisibleMarkers);
      mapInstanceRef.current = map;
    }

    const map = mapInstanceRef.current;
    const layerGroup = markersLayerRef.current;
    if (layerGroup) layerGroup.clearLayers();
    markersRef.current = {};
    entriesRef.current = [];

    if (spots.length === 0) return;

    const bounds = L.latLngBounds([]);

    spots.forEach((spot) => {
      const isSelected = selectedSpotRef.current?.id === spot.id;
      const marker = L.marker([spot.latitude, spot.longitude], {
        icon: createCustomIcon(spot, isSelected),
        title: spot.name,
      });

      const priceText =
        spot.rule_type === "NO_PARKING"
          ? "No Parking Zone"
          : spot.price_per_hour > 0
          ? `Paid: ₹${spot.price_per_hour}/hr`
          : spot.is_paid
          ? "Paid Parking"
          : "Free Parking";

      const popupHtml = `
        <div style="font-family: inherit; min-width: 185px; padding: 4px;">
          <div style="font-size: 10px; font-weight: 800; color: #1C4178; text-transform: uppercase;">
            ${spot.city}
          </div>
          <div style="font-size: 14px; font-weight: 800; color: #111827; margin-bottom: 4px;">
            ${spot.name}
          </div>
          <div style="font-size: 12px; color: #475569; margin-bottom: 6px;">
            ${priceText}
          </div>
          <div style="font-size: 11px; color: #16a34a; font-weight: 700;">
            Car: ${spot.available_car_slots}/${spot.total_car_slots} &middot; Bike: ${spot.available_bike_slots}/${spot.total_bike_slots}
          </div>
        </div>
      `;

      marker.bindPopup(popupHtml);
      marker.on("click", () => onSelectSpot(spot));

      const price = Number(spot.price_per_hour) || 0;
      const isNoParking = (spot.rule_type || "").toUpperCase() === "NO_PARKING";
      const isUnnamedOsm =
        /^Unnamed Parking/i.test(spot.name || "") || /^Chandigarh Parking \(osm_/i.test(spot.name || "");
      const priority =
        !isNoParking && price > 0
          ? 1000 + price
          : !isNoParking && !isUnnamedOsm
          ? 500 + (spot.is_paid ? 40 : 0) + (spot.available_car_slots > 0 ? 20 : 0)
          : isNoParking
          ? 300
          : (spot.available_car_slots + spot.available_bike_slots > 0 ? 100 : 10) + (spot.is_paid ? 5 : 0);

      markersRef.current[spot.id] = marker;
      entriesRef.current.push({ spot, marker, priority, lastSelected: isSelected });
      bounds.extend([spot.latitude, spot.longitude]);
    });

    if (!selectedSpotRef.current && spots.length > 0) {
      map.fitBounds(bounds, { padding: [50, 50], maxZoom: 13 });
    }
    updateVisibleMarkers();
  }, [spots, onSelectSpot]);

  useEffect(() => {
    const map = mapInstanceRef.current;
    if (!map) return;

    if (tileLayerRef.current) {
      map.removeLayer(tileLayerRef.current);
    }

    const nextTileUrl =
      mapMode === "satellite"
        ? "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
        : "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";

    const nextAttrib =
      mapMode === "satellite"
        ? "Tiles &copy; Esri"
        : '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

    tileLayerRef.current = L.tileLayer(nextTileUrl, { attribution: nextAttrib, maxZoom: 19 }).addTo(map);
  }, [mapMode]);

  useEffect(() => {
    updateVisibleMarkers();
    if (selectedSpot && mapInstanceRef.current) {
      mapInstanceRef.current.flyTo([selectedSpot.latitude, selectedSpot.longitude], 15, { duration: 1.0 });
      const targetMarker = markersRef.current[selectedSpot.id];
      if (targetMarker) targetMarker.openPopup();
    }
  }, [selectedSpot]);

  return (
    <div className="relative w-full h-full min-h-[460px] bg-[#EEF2F6]">
      <div ref={mapContainerRef} className="w-full h-full" />

      {/* Top-Right Street / Satellite Pill */}
      <div className="absolute top-4 right-4 z-[450] bg-white rounded-xl border border-slate-200 shadow-md p-1 flex items-center gap-1">
        <button
          type="button"
          onClick={() => setMapMode("street")}
          className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all flex items-center gap-1.5 ${
            mapMode === "street" ? "bg-[#1C4178] text-white shadow-sm" : "text-[#374151] hover:text-[#111827]"
          }`}
        >
          <MapIcon className="w-3.5 h-3.5" />
          <span>Street</span>
        </button>
        <button
          type="button"
          onClick={() => setMapMode("satellite")}
          className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all flex items-center gap-1.5 ${
            mapMode === "satellite" ? "bg-[#1C4178] text-white shadow-sm" : "text-[#374151] hover:text-[#111827]"
          }`}
        >
          <Satellite className="w-3.5 h-3.5" />
          <span>Satellite</span>
        </button>
      </div>

      {/* Bottom-Right Stacked +/- Zoom Controls */}
      <div className="absolute bottom-6 right-4 z-[450] bg-white border border-slate-200 rounded-xl shadow-md overflow-hidden flex flex-col divide-y divide-slate-200">
        <button
          type="button"
          onClick={() => mapInstanceRef.current?.zoomIn()}
          aria-label="Zoom in"
          className="w-9 h-9 hover:bg-slate-50 active:bg-slate-100 text-[#111827] flex items-center justify-center transition-colors"
        >
          <Plus className="w-4 h-4" />
        </button>
        <button
          type="button"
          onClick={() => mapInstanceRef.current?.zoomOut()}
          aria-label="Zoom out"
          className="w-9 h-9 hover:bg-slate-50 active:bg-slate-100 text-[#111827] flex items-center justify-center transition-colors"
        >
          <Minus className="w-4 h-4" />
        </button>
      </div>
    </div>
  );
}
