/**
 * OVAPI Stop Finder - JavaScript
 * 
 * Provides search functionality for finding timing point codes
 */

class OVAPIStopFinder {
    constructor() {
        this.cities = [];
        this.stopsByCity = {};
        this.linesByStop = {};
        this.currentCity = null;
        this.currentStops = [];
        this.selectedTPCs = new Set();
        
        this.citySelect = document.getElementById('city-select');
        this.citySuggestions = document.getElementById('city-suggestions');
        this.stopSearch = document.getElementById('stop-search');
        this.lineFilter = document.getElementById('line-filter');
        this.resultsContainer = document.getElementById('results-container');
        this.lastUpdateElement = document.getElementById('last-update');
        this.selectionTools = document.getElementById('selection-tools');
        this.selectedCount = document.getElementById('selected-count');
        this.pairMode = false;
        this.nameGroups = {};
        
        this.init();
    }
    
    async init() {
        try {
            await this.loadData();
            this.setupEventListeners();
            this.handleUrlRoute();
            if (!this.currentCity) {
                this.showEmptyState();
            }
        } catch (error) {
            this.showError('Failed to load data. Please refresh the page.');
            console.error('Initialization error:', error);
        }
    }
    
    handleUrlRoute() {
        // Support URLs like /site/Utrecht or /site/#Utrecht
        const path = window.location.pathname;
        const hash = window.location.hash.slice(1);
        const cityFromPath = decodeURIComponent(path.split('/').pop());
        const cityName = hash || (cityFromPath !== 'index.html' && cityFromPath !== 'site' ? cityFromPath : '');
        
        if (cityName) {
            const city = this.cities.find(c => c.name.toLowerCase() === cityName.toLowerCase());
            if (city) {
                this.citySelect.value = city.name;
                this.handleCityChange();
            }
        }
    }
    
    updateUrl(cityName) {
        if (cityName) {
            const url = `#${encodeURIComponent(cityName)}`;
            window.history.pushState({city: cityName}, '', url);
        } else {
            window.history.pushState({}, '', window.location.pathname);
        }
    }
    
    async loadData() {
        try {
            // Determine base path for data files
            // If running on GitHub Pages, use the repo path, otherwise use relative path
            const isGitHubPages = window.location.hostname.includes('github.io');
            const basePath = isGitHubPages 
                ? 'https://william-sy.github.io/ovapi-tpc-finder/data'
                : '../data';
            
            // Load cities list
            const citiesResponse = await fetch(`${basePath}/cities.json`);
            if (!citiesResponse.ok) throw new Error('Failed to load cities');
            this.cities = await citiesResponse.json();
            
            // Load stops by city
            const stopsResponse = await fetch(`${basePath}/stops_by_city.json`);
            if (!stopsResponse.ok) throw new Error('Failed to load stops');
            this.stopsByCity = await stopsResponse.json();
            
            // Load lines by stop
            const linesByStopResponse = await fetch(`${basePath}/lines_by_stop.json`);
            if (!linesByStopResponse.ok) throw new Error('Failed to load lines');
            this.linesByStop = await linesByStopResponse.json();
            
            this.populateCitySelect();
            this.updateLastUpdateTime();
        } catch (error) {
            console.error('Error loading data:', error);
            throw error;
        }
    }
    
    populateCitySelect() {
        // Sort cities by name
        this.cities.sort((a, b) => a.name.localeCompare(b.name));
        this.citySelect.placeholder = 'Start typing city name...';
    }
    
    showCitySuggestions(query) {
        if (!query) {
            this.citySuggestions.classList.remove('active');
            return;
        }
        
        const filtered = this.cities.filter(city => 
            city.name.toLowerCase().includes(query.toLowerCase())
        ).slice(0, 10);
        
        if (filtered.length === 0) {
            this.citySuggestions.classList.remove('active');
            return;
        }
        
        this.citySuggestions.innerHTML = '';
        filtered.forEach(city => {
            const item = document.createElement('div');
            item.className = 'suggestion-item';
            item.textContent = `${city.name} (${city.stop_count} stops)`;
            item.onclick = () => {
                this.citySelect.value = city.name;
                this.citySuggestions.classList.remove('active');
                this.handleCityChange();
            };
            this.citySuggestions.appendChild(item);
        });
        
        this.citySuggestions.classList.add('active');
    }
    
    setupEventListeners() {
        // City autocomplete
        let cityTimeout;
        this.citySelect.addEventListener('input', () => {
            clearTimeout(cityTimeout);
            cityTimeout = setTimeout(() => {
                this.showCitySuggestions(this.citySelect.value);
            }, 200);
        });
        
        // Close suggestions when clicking outside
        document.addEventListener('click', (e) => {
            if (!this.citySelect.contains(e.target) && !this.citySuggestions.contains(e.target)) {
                this.citySuggestions.classList.remove('active');
            }
        });
        
        // Debounce search input
        let searchTimeout;
        this.stopSearch.addEventListener('input', () => {
            clearTimeout(searchTimeout);
            searchTimeout = setTimeout(() => this.handleSearch(), 300);
        });
        
        // Line filter
        let lineTimeout;
        this.lineFilter.addEventListener('input', () => {
            clearTimeout(lineTimeout);
            lineTimeout = setTimeout(() => this.handleSearch(), 300);
        });
        
        // Real-time only filter
        document.getElementById('realtime-only-filter')?.addEventListener('change', () => {
            this.handleSearch();
        });
        
        // Selection tool buttons
        document.getElementById('select-all-btn')?.addEventListener('click', () => this.selectAll());
        document.getElementById('deselect-all-btn')?.addEventListener('click', () => this.deselectAll());
        document.getElementById('select-pairs-btn')?.addEventListener('click', () => this.togglePairMode());
        document.getElementById('copy-selected-btn')?.addEventListener('click', () => this.copySelected());
        
        // View toggle buttons
        document.getElementById('view-cards-btn')?.addEventListener('click', () => this.setView('cards'));
        document.getElementById('view-list-btn')?.addEventListener('click', () => this.setView('list'));
        
        // Load saved view preference
        const savedView = localStorage.getItem('preferredView') || 'cards';
        this.setView(savedView, false);
    }
    
    setView(viewType, savePreference = true) {
        const container = this.resultsContainer;
        const cardsBtn = document.getElementById('view-cards-btn');
        const listBtn = document.getElementById('view-list-btn');
        
        if (viewType === 'list') {
            container.classList.remove('view-cards');
            container.classList.add('view-list');
            cardsBtn?.classList.remove('active');
            listBtn?.classList.add('active');
        } else {
            container.classList.remove('view-list');
            container.classList.add('view-cards');
            cardsBtn?.classList.add('active');
            listBtn?.classList.remove('active');
        }
        
        if (savePreference) {
            localStorage.setItem('preferredView', viewType);
        }
    }
    
    handleCityChange() {
        const selectedCity = this.citySelect.value.trim();
        
        // Check if city exists
        const cityExists = this.cities.some(c => c.name === selectedCity);
        
        if (!selectedCity || !cityExists) {
            this.stopSearch.disabled = true;
            this.lineFilter.disabled = true;
            this.stopSearch.value = '';
            this.lineFilter.value = '';
            this.currentCity = null;
            this.showEmptyState();
            return;
        }
        
        this.currentCity = selectedCity;
        this.stopSearch.disabled = false;
        this.lineFilter.disabled = false;
        this.stopSearch.focus();
        
        // Update URL
        this.updateUrl(selectedCity);
        
        // Show all stops for selected city
        this.handleSearch();
    }
    
    handleSearch() {
        if (!this.currentCity) return;
        
        const query = this.stopSearch.value.toLowerCase().trim();
        const lineQuery = this.lineFilter.value.toLowerCase().trim();
        const realtimeOnly = document.getElementById('realtime-only-filter')?.checked || false;
        let stops = this.stopsByCity[this.currentCity] || [];
        
        // Filter by real-time availability
        if (realtimeOnly) {
            stops = stops.filter(stop => stop.hasRealtime);
        }
        
        // Filter by stop name or TPC
        if (query) {
            stops = stops.filter(stop => 
                stop.name.toLowerCase().includes(query) ||
                stop.tpc.includes(query)
            );
        }
        
        // Filter by line number
        if (lineQuery) {
            stops = stops.filter(stop => {
                const lines = this.linesByStop[stop.tpc] || [];
                return lines.some(line => 
                    line.number?.toLowerCase().includes(lineQuery)
                );
            });
        }
        
        this.showStops(stops, query);
    }
    
    showStops(stops, query = '') {
        if (!stops || stops.length === 0) {
            this.showNoResults(query);
            return;
        }
        
        this.currentStops = stops;
        
        const grid = document.createElement('div');
        grid.className = 'results-grid';
        
        stops.forEach(stop => {
            const card = this.createStopCard(stop);
            grid.appendChild(card);
        });
        
        this.resultsContainer.innerHTML = '';
        this.resultsContainer.appendChild(grid);
        
        // Highlight pairs and update selection UI
        this.highlightPairs();
        this.updateSelectionUI();
        
        // Show selection tools if any stops
        if (stops.length > 0) {
            this.selectionTools.style.display = 'flex';
        }
    }
    
    createStopCard(stop) {
        const card = document.createElement('div');
        card.className = 'stop-card';
        card.dataset.tpc = stop.tpc;
        card.dataset.name = stop.name;
        
        const header = document.createElement('div');
        header.className = 'stop-card-header';
        
        // Checkbox for selection
        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.className = 'stop-card-checkbox';
        checkbox.checked = this.selectedTPCs.has(stop.tpc);
        checkbox.onclick = (e) => {
            e.stopPropagation();
            this.toggleSelection(stop.tpc);
        };
        
        // Info section wrapper for list view
        const infoSection = document.createElement('div');
        infoSection.className = 'stop-info-section';
        
        const name = document.createElement('div');
        name.className = 'stop-name';
        name.textContent = stop.name;
        
        const tpcContainer = document.createElement('div');
        tpcContainer.className = 'stop-tpc';
        
        const tpcLabel = document.createElement('span');
        tpcLabel.className = 'tpc-label';
        tpcLabel.textContent = 'TPC:';
        
        const tpcCode = document.createElement('span');
        tpcCode.className = 'tpc-code';
        tpcCode.textContent = stop.tpc;
        
        tpcContainer.appendChild(tpcLabel);
        tpcContainer.appendChild(tpcCode);
        
        const area = document.createElement('span');
        area.className = 'stop-area';
        area.textContent = `Area: ${stop.area}`;
        
        infoSection.appendChild(name);
        infoSection.appendChild(tpcContainer);
        
        header.appendChild(checkbox);
        header.appendChild(infoSection);
        
        // TPC action buttons container
        const tpcActions = document.createElement('div');
        tpcActions.className = 'tpc-actions';
        
        const copyButton = document.createElement('button');
        copyButton.className = 'copy-button';
        copyButton.textContent = 'Copy TPC';
        copyButton.onclick = (e) => {
            e.stopPropagation();
            this.copyToClipboard(stop.tpc, copyButton);
        };
        tpcActions.appendChild(copyButton);
        
        // OVAPI link button (only if real-time available)
        if (stop.hasRealtime) {
            const ovapiLink = document.createElement('a');
            ovapiLink.href = `http://v0.ovapi.nl/tpc/${stop.tpc}`;
            ovapiLink.target = '_blank';
            ovapiLink.className = 'link-btn compact';
            ovapiLink.textContent = '🔗 OVAPI';
            ovapiLink.onclick = (e) => e.stopPropagation();
            tpcActions.appendChild(ovapiLink);
        }
        
        // Coordinates as map button or text
        const coordinates = document.createElement('div');
        coordinates.className = 'stop-coordinates coordinates';
        if (stop.lat && stop.lon) {
            const mapButton = document.createElement('a');
            mapButton.href = `https://www.openstreetmap.org/?mlat=${stop.lat}&mlon=${stop.lon}&zoom=18`;
            mapButton.target = '_blank';
            mapButton.className = 'link-btn compact map-btn';
            mapButton.textContent = `📍 ${stop.lat.toFixed(6)}, ${stop.lon.toFixed(6)}`;
            mapButton.onclick = (e) => e.stopPropagation();
            coordinates.appendChild(mapButton);
        } else {
            coordinates.textContent = '📍 Coordinates not available';
            coordinates.style.color = '#94a3b8';
        }
        
        // Add operator and user stop code info
        const metaInfo = document.createElement('div');
        metaInfo.className = 'stop-meta';
        if (stop.operator) {
            metaInfo.innerHTML += `<span class="meta-tag">Operator: ${stop.operator}</span>`;
        }
        if (stop.userStopCode) {
            metaInfo.innerHTML += `<span class="meta-tag">Stop Code: ${stop.userStopCode}</span>`;
        }
        if (stop.hasRealtime) {
            metaInfo.innerHTML += `<span class="meta-tag realtime">🟢 Real-time data</span>`;
        }
        
        // Add lines information
        const lines = this.linesByStop[stop.tpc];
        let linesSection = null;
        
        if (lines && lines.length > 0) {
            linesSection = document.createElement('div');
            linesSection.className = 'stop-lines lines-section';
            
            const linesTitle = document.createElement('div');
            linesTitle.className = 'lines-title';
            linesTitle.textContent = `Lines (${lines.length}):`;
            linesSection.appendChild(linesTitle);
            
            const linesContainer = document.createElement('div');
            linesContainer.className = 'lines-container';
            
            lines.forEach(line => {
                const lineTag = document.createElement('span');
                lineTag.className = `line-tag ${(line.type || 'bus').toLowerCase()}`;
                lineTag.textContent = line.number || '?';
                lineTag.title = `${line.name || 'Unknown'} → ${line.destination || 'Unknown'}`;
                linesContainer.appendChild(lineTag);
            });
            
            linesSection.appendChild(linesContainer);
        }
        
        // Assemble card
        card.appendChild(header);
        card.appendChild(tpcContainer);
        card.appendChild(tpcActions);
        if (metaInfo.innerHTML) card.appendChild(metaInfo);
        if (linesSection) card.appendChild(linesSection);
        card.appendChild(coordinates);
        
        // Click card for pair mode or regular copy
        card.onclick = () => {
            if (this.pairMode && card.classList.contains('pair-highlight')) {
                this.handlePairClick(stop.name);
            } else {
                this.copyToClipboard(stop.tpc, copyButton);
            }
        };
        
        return card;
    }
    
    async copyToClipboard(text, button, customMessage = null) {
        try {
            await navigator.clipboard.writeText(text);
            
            // Visual feedback
            if (button) {
                const originalText = button.textContent;
                button.textContent = customMessage || 'Copied!';
                button.classList.add('copied');
                
                setTimeout(() => {
                    button.textContent = originalText;
                    button.classList.remove('copied');
                }, 2000);
            } else if (customMessage) {
                // Show toast notification
                const toast = document.createElement('div');
                toast.className = 'toast-notification';
                toast.textContent = customMessage;
                document.body.appendChild(toast);
                setTimeout(() => toast.remove(), 2000);
            }
        } catch (error) {
            console.error('Failed to copy:', error);
            alert(`Failed to copy. Text: ${text}`);
        }
    }
    
    toggleSelection(tpc) {
        if (this.selectedTPCs.has(tpc)) {
            this.selectedTPCs.delete(tpc);
        } else {
            this.selectedTPCs.add(tpc);
        }
        this.updateSelectionUI();
    }
    
    selectAll() {
        this.currentStops.forEach(stop => this.selectedTPCs.add(stop.tpc));
        this.updateSelectionUI();
    }
    
    deselectAll() {
        this.selectedTPCs.clear();
        this.updateSelectionUI();
    }
    
    togglePairMode() {
        this.pairMode = !this.pairMode;
        const btn = document.getElementById('select-pairs-btn');
        
        if (this.pairMode) {
            btn.textContent = 'Exit Pair Mode';
            btn.classList.add('active');
            // Add visual cue to pairs
            document.querySelectorAll('.stop-card.pair-highlight').forEach(card => {
                card.style.cursor = 'pointer';
                card.style.opacity = '1';
            });
            document.querySelectorAll('.stop-card:not(.pair-highlight)').forEach(card => {
                card.style.opacity = '0.5';
            });
        } else {
            btn.textContent = 'Select Pairs';
            btn.classList.remove('active');
            document.querySelectorAll('.stop-card').forEach(card => {
                card.style.cursor = '';
                card.style.opacity = '1';
            });
        }
    }
    
    handlePairClick(stopName) {
        if (!this.pairMode) return;
        
        // Find all stops with this name
        const pairTPCs = this.currentStops
            .filter(s => s.name === stopName)
            .map(s => s.tpc)
            .sort();
        
        if (pairTPCs.length < 2) return;
        
        // Copy as CSV format
        const csv = pairTPCs.join(', ');
        this.copyToClipboard(csv, null, `Copied ${pairTPCs.length} stops`);
    }
    
    updateSelectionUI() {
        // Update checkboxes
        document.querySelectorAll('.stop-card').forEach(card => {
            const tpc = card.dataset.tpc;
            const checkbox = card.querySelector('.stop-card-checkbox');
            if (checkbox) {
                checkbox.checked = this.selectedTPCs.has(tpc);
            }
            card.classList.toggle('selected', this.selectedTPCs.has(tpc));
        });
        
        // Update count display
        const count = this.selectedTPCs.size;
        this.selectedCount.textContent = count > 0 ? `${count} selected` : '';
        
        // Show/hide selection tools
        if (count > 0) {
            this.selectionTools.style.display = 'flex';
        }
    }
    
    highlightPairs() {
        // Group stops by name
        this.nameGroups = {};
        document.querySelectorAll('.stop-card').forEach(card => {
            const name = card.dataset.name;
            if (!this.nameGroups[name]) {
                this.nameGroups[name] = [];
            }
            this.nameGroups[name].push(card);
        });
        
        // Highlight cards with pairs and add hover handlers
        Object.values(this.nameGroups).forEach(cards => {
            if (cards.length >= 2) {
                cards.forEach(card => {
                    card.classList.add('pair-highlight');
                    
                    // Add hover handlers
                    card.addEventListener('mouseenter', () => {
                        if (this.pairMode) {
                            cards.forEach(c => c.classList.add('pair-hover'));
                        }
                    });
                    
                    card.addEventListener('mouseleave', () => {
                        cards.forEach(c => c.classList.remove('pair-hover'));
                    });
                });
            }
        });
    }
    
    async copySelected() {
        if (this.selectedTPCs.size === 0) return;
        
        const tpcs = Array.from(this.selectedTPCs).sort().join(',');
        
        try {
            await navigator.clipboard.writeText(tpcs);
            
            const btn = document.getElementById('copy-selected-btn');
            const originalText = btn.textContent;
            btn.textContent = '✓ Copied!';
            
            setTimeout(() => {
                btn.textContent = originalText;
            }, 2000);
        } catch (error) {
            console.error('Failed to copy:', error);
            alert(`TPCs: ${tpcs}`);
        }
    }
    
    showEmptyState() {
        this.resultsContainer.innerHTML = `
            <div class="empty-state">
                <p>👆 Select a city and search for stops to find timing point codes</p>
            </div>
        `;
        this.selectionTools.style.display = 'none';
    }
    
    showNoResults(query) {
        this.resultsContainer.innerHTML = `
            <div class="no-results">
                <p>No stops found${query ? ` for "${query}"` : ''}</p>
                <p class="mt-1">Try a different search term or select another city</p>
            </div>
        `;
        this.selectionTools.style.display = 'none';
    }
    
    showError(message) {
        this.resultsContainer.innerHTML = `
            <div class="error-message">
                <strong>Error</strong>
                <p>${message}</p>
            </div>
        `;
        this.selectionTools.style.display = 'none';
    }
    
    async updateLastUpdateTime() {
        try {
            // Try to get metadata from a timestamp file if available
            // For now, just show current date
            const now = new Date();
            this.lastUpdateElement.textContent = `Last updated: ${now.toLocaleDateString()}`;
        } catch (error) {
            this.lastUpdateElement.textContent = 'Last updated: Unknown';
        }
    }
}

// Initialize when DOM is ready
document.addEventListener('DOMContentLoaded', () => {
    window.stopFinder = new OVAPIStopFinder();
});
