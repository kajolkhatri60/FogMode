import { useMemo } from 'react';
import { useTexture } from '@react-three/drei';
import * as THREE from 'three';

function setupRepeat(tex: THREE.Texture, rx: number, ry: number, srgb = false) {
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(rx, ry);
  tex.anisotropy = 8;
  tex.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace;
  tex.needsUpdate = true;
}

export function useStationPbrTextures() {
  const raw = useTexture({
    satellite: '/textures/kyn_satellite.jpg',
    concreteDiff: '/textures/concrete_diff.jpg',
    concreteNor: '/textures/concrete_nor.jpg',
    concreteRough: '/textures/concrete_rough.jpg',
    corrugatedDiff: '/textures/corrugated_diff.jpg',
    corrugatedNor: '/textures/corrugated_nor.jpg',
    corrugatedRough: '/textures/corrugated_rough.jpg',
    skyBlueRoof: '/textures/sky_blue_roof.jpg',
    ballastDiff: '/textures/ballast_diff.jpg',
    ballastNor: '/textures/ballast_nor.jpg',
    ballastRough: '/textures/ballast_rough.jpg',
    asphaltDiff: '/textures/asphalt_diff.jpg',
    asphaltNor: '/textures/asphalt_nor.jpg',
    asphaltRough: '/textures/asphalt_rough.jpg',
    plasterDiff: '/textures/plaster_diff.jpg',
    plasterNor: '/textures/plaster_nor.jpg',
    plasterRough: '/textures/plaster_rough.jpg',
    urbanFacade: '/textures/urban_facade.jpg',
    paveDiff: '/textures/pave_tiles_diff.jpg',
    paveNor: '/textures/pave_tiles_nor.jpg',
    paveRough: '/textures/pave_tiles_rough.jpg',
    copingRedWhite: '/textures/coping_red_white.jpg',
    colHazard: '/textures/col_hazard.jpg',
    pfEdgeTiles: '/textures/pf_edge_tiles.jpg',
    fobWiremesh: '/textures/fob_wiremesh.png',
    treeCanopy: '/textures/tree_canopy.png',
    signboard: '/textures/kyn_signboard.jpg',
    ledBoard: '/textures/led_board.jpg',
    lhbRedSide: '/textures/lhb_red_side.jpg',
    icfBlueSide: '/textures/icf_blue_side.jpg',
    emuMumbaiSide: '/textures/emu_mumbai_side.jpg',
    wap7Front: '/textures/wap7_front.jpg',
  });

  return useMemo(() => {
    raw.satellite.colorSpace = THREE.SRGBColorSpace;
    raw.satellite.anisotropy = 8;

    setupRepeat(raw.concreteDiff, 24, 1.5, true);
    setupRepeat(raw.concreteNor, 24, 1.5, false);
    setupRepeat(raw.concreteRough, 24, 1.5, false);

    setupRepeat(raw.corrugatedDiff, 10, 2, true);
    setupRepeat(raw.corrugatedNor, 10, 2, false);
    setupRepeat(raw.corrugatedRough, 10, 2, false);
    setupRepeat(raw.skyBlueRoof, 12, 1.2, true);

    setupRepeat(raw.ballastDiff, 36, 2.2, true);
    setupRepeat(raw.ballastNor, 36, 2.2, false);
    setupRepeat(raw.ballastRough, 36, 2.2, false);

    setupRepeat(raw.asphaltDiff, 22, 1.8, true);
    setupRepeat(raw.asphaltNor, 22, 1.8, false);
    setupRepeat(raw.asphaltRough, 22, 1.8, false);

    setupRepeat(raw.plasterDiff, 4, 2, true);
    setupRepeat(raw.plasterNor, 4, 2, false);
    setupRepeat(raw.plasterRough, 4, 2, false);
    setupRepeat(raw.urbanFacade, 1, 1, true);

    setupRepeat(raw.paveDiff, 6, 3, true);
    setupRepeat(raw.paveNor, 6, 3, false);
    setupRepeat(raw.paveRough, 6, 3, false);

    setupRepeat(raw.copingRedWhite, 38, 1, true);
    setupRepeat(raw.colHazard, 2, 1.5, true);
    setupRepeat(raw.pfEdgeTiles, 34, 1, true);
    setupRepeat(raw.fobWiremesh, 4, 1.6, true);

    raw.treeCanopy.colorSpace = THREE.SRGBColorSpace;
    raw.signboard.colorSpace = THREE.SRGBColorSpace;
    raw.ledBoard.colorSpace = THREE.SRGBColorSpace;
    raw.lhbRedSide.colorSpace = THREE.SRGBColorSpace;
    raw.icfBlueSide.colorSpace = THREE.SRGBColorSpace;
    raw.emuMumbaiSide.colorSpace = THREE.SRGBColorSpace;
    raw.wap7Front.colorSpace = THREE.SRGBColorSpace;
    return raw;
  }, [raw]);
}

export type StationPbrSet = ReturnType<typeof useStationPbrTextures>;