const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

for (const file of ['index.html', 'templates/index.html']) {
    const source = fs.readFileSync(file, 'utf8');
    const section = (start, end) => source.slice(source.indexOf(start), source.indexOf(end, source.indexOf(start)));
    let clock = 1000, sequence = 0, routeOffset = 0.0001, fail = false;
    let created = 0, writes = [];
    const frames = new Map();
    const noop = () => {};
    const marker = {
        point: null,
        setLatLng(p) { this.point = {lat: p[0], lng: p[1]}; writes.push([...p]); return this; },
        getLatLng() { return this.point; },
        addTo() { return this; }, bindPopup() { return this; }
    };
    const context = {
        console: {warn: noop}, performance: {now: () => clock},
        requestAnimationFrame(fn) { frames.set(++sequence, fn); return sequence; },
        cancelAnimationFrame(id) { frames.delete(id); },
        marqueurUtilisateur: null, animationPositionUtilisateur: null,
        cibleAnimationPositionUtilisateur: null, instantDerniereTramePositionUtilisateur: 0,
        capAnimationPositionUtilisateur: NaN, dureeAnticipationPositionMs: 1350,
        dureeAnticipationPositionHorsGuidageMs: 900,
        latitudeUtilisateur: null, longitudeUtilisateur: null,
        navigationActive: true, utilisateurEnMouvement: false, vitesseUtilisateurMps: 0,
        dernierCapUtilisateur: 0, dateDernierCapFiable: 0,
        capAffichageStabilise: NaN, capFlecheStabilise: 0, capCarteStabilise: 0,
        premierCentrageUtilisateur: true, dernierePositionGpsRecue: 0,
        gpsPermissionRefusee: false,
        L: {divIcon: x => x, marker(p) { created++; return marker.setLatLng(p); }},
        map: {getZoom: () => 16, setView: noop},
        document: {getElementById: () => ({})},
        memoriserAccordGeolocalisation: noop, capTelephoneFiable: () => false,
        calculerCapItineraireDevant: () => 0, distanceItineraireMetres: () => 0,
        capNavigationFiable: () => 0, lisserCap: (a, b) => b,
        calculerCapDeplacement: () => 0,
        actualiserOrientationFlecheUtilisateur: noop,
        actualiserModeNuitCarte() { if (fail) throw new Error('test'); },
        actualiserStationsSelonPosition: noop, actualiserRentabiliteDepuisGps: noop,
        actualiserGuidageNavigation: noop, actualiserEncadreDestinationNavigation: noop,
        verifierEcartItineraire: noop, verifierRavitaillementPlusRentablePendantNavigation: noop,
        creerAncreRouteAnimation: () => null, avancerDepuisAncreRoute: () => null,
        calculerPointDevant: (lat, lng) => ({latitude: lat, longitude: lng}),
        suivrePositionGpsSurCarte: noop,
        positionAfficheeUtilisateurSurRoute: (lat, lng) => routeOffset === null
            ? null : ({latitude: lat, longitude: lng + routeOffset, cap: 0})
    };
    vm.createContext(context);
    vm.runInContext([
        section('function afficherPositionGpsMinimale(', 'async function obtenirPositionGpsActuelle('),
        section('function traiterPositionGps(', 'function gererErreurGps('),
        section('function positionPrediteAnimationUtilisateur(', 'function definirStationsEconomie('),
        section('function lisserPositionAffichee(', 'function reinitialiserCameraSuivi(')
    ].join('\n'), context);
    const gps = (lat = 43, lng = 5, speed = 0) => ({coords: {latitude: lat, longitude: lng, accuracy: 10, heading: null, speed}});
    function advance(ms) {
        for (let elapsed = 0; elapsed < ms; elapsed += 16) {
            clock += 16;
            const pending = [...frames.values()]; frames.clear();
            pending.forEach(fn => fn(clock));
        }
    }
    context.traiterPositionGps(gps()); advance(2500);
    assert.equal(created, 1, 'premier affichage GPS conservé');
    assert.ok(Math.abs(marker.point.lng - 5.0001) < 0.000001, 'position ajustée au trajet');
    writes = [];
    for (let i = 0; i < 12; i++) {
        context.traiterPositionGps(gps());
        assert.ok(marker.point.lng > 5.00009, 'aucun retour au GPS brut entre deux animations');
        advance(500);
    }
    assert.ok(writes.every(p => p[1] > 5.00009), 'flèche stable pendant six secondes à l’arrêt');
    routeOffset = null;
    context.navigationActive = false;
    context.traiterPositionGps(gps(43.001, 5.001, 8)); advance(2500);
    assert.ok(marker.point.lat > 43.00099 && marker.point.lng > 5.00099, 'déplacement réel suivi hors guidage');
    context.navigationActive = true;
    routeOffset = 0.0001;
    context.traiterPositionGps(gps(43.002, 5.002, 8)); advance(2500);
    assert.ok(marker.point.lat > 43.00199 && marker.point.lng > 5.00209, 'déplacement réel suivi en guidage');
    context.traiterPositionGps(gps(43.003, 5.003, 8));
    assert.ok(frames.size > 0);
    fail = true;
    context.traiterPositionGps(gps(43.004, 5.004));
    assert.equal(frames.size, 0, 'animation annulée avant le secours');
    assert.equal(context.cibleAnimationPositionUtilisateur, null);
    assert.equal(marker.point.lat, 43.004, 'position de secours disponible');
    advance(500);
    assert.equal(marker.point.lng, 5.004, 'aucune ancienne animation après le secours');
    fail = false;
    context.traiterPositionGps(gps(43.004, 5.004)); advance(2500);
    assert.ok(marker.point.lng > 5.00409, 'reprise normale après une erreur');
    console.log(file + ': arrêt, mouvement, secours et reprise validés');
}
