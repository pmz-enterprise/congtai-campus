#!/usr/bin/env python3
"""Actual Blender reopen, geometry-preservation and hidden-comparison checks."""
from pathlib import Path
import argparse,hashlib,importlib.util,json,sys
import bpy

ROOT=Path(__file__).resolve().parents[1]
REVIEW=ROOT/'artifacts/road-network-review/blender'
SOURCE=ROOT/'public/models/handan-no1-congtai-structure.glb'


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


def canonical(rows):return sorted((r['partId'],r['entityId'],r['vertices'],r['polygons'],r['geometrySha256'])for r in rows)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review-dir',type=Path,default=REVIEW)
    parser.add_argument('--expected-source-sha')
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:]if'--'in sys.argv else[])
    review=args.review_dir.resolve();review.mkdir(parents=True,exist_ok=True)
    visual=module('road_render',ROOT/'scripts/render-road-network-blend.py')
    detailed=module('detail_builder',ROOT/'scripts/build-detailed-blend.py')
    campus=ROOT/'public/models/handan-no1-congtai.blend';detail=ROOT/'public/models/handan-no1-congtai-detailed.blend'
    source_sha=sha(SOURCE);before={str(p.relative_to(ROOT)):sha(p)for p in[campus,detail,SOURCE]}
    if args.expected_source_sha and source_sha!=args.expected_source_sha:raise ValueError('Frozen source hash differs')
    bpy.ops.wm.open_mainfile(filepath=str(campus));bpy.context.view_layer.update()
    imported=[o for o in bpy.context.scene.objects if'importedSourceEntityId'in o]
    campus_rows=visual.geometry_fingerprint(imported)
    assert bpy.context.scene.get('sourceGlbSha256')==source_sha
    bpy.ops.wm.open_mainfile(filepath=str(detail));bpy.context.view_layer.update()
    assert len(bpy.data.scenes)==2
    scan_reports=[]
    for dataset_id in['boxue','garden-b']:
        scene=next(s for s in bpy.data.scenes if s.get('datasetId')==dataset_id)
        scan_reports.append(detailed.verify_observed(scene,ROOT/f'public/reconstruction/detailed/{dataset_id}/observed-surfaces.glb',dataset_id))
    boxue=next(s for s in bpy.data.scenes if s.get('datasetId')=='boxue')
    comparisons=[c for c in boxue.collection.children if c.get('interpretedComparison')]
    assert len(comparisons)==1
    comparison=comparisons[0]
    assert comparison.hide_render and comparison.hide_viewport and comparison.get('sourceSha256')==source_sha
    # Blender does not evaluate matrix_world for an entirely hidden collection
    # immediately after file load. Temporarily evaluate it, without saving or
    # touching transforms, then restore its hidden display flag.
    bpy.context.window.scene=boxue
    comparison.hide_viewport=False
    bpy.context.view_layer.update()
    detail_rows=visual.geometry_fingerprint(list(comparison.objects))
    comparison.hide_viewport=True
    garden=next(s for s in bpy.data.scenes if s.get('datasetId')=='garden-b')
    assert not any(o.get('structuralComparison')for o in garden.objects)
    assert garden.get('notCampusRegistered')
    # Independent fresh native importer is the correct comparison for this
    # structural delivery; no claim of raw accessor vertex-count equivalence.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(SOURCE),import_pack_images=True,merge_vertices=False)
    bpy.context.view_layer.update()
    fresh_rows=visual.geometry_fingerprint(list(bpy.context.scene.objects))
    assert canonical(campus_rows)==canonical(fresh_rows),'Saved campus differs from fresh frozen GLB import'
    assert canonical(detail_rows)==canonical(fresh_rows),'Hidden structural comparison differs from fresh GLB import'
    after={str(p.relative_to(ROOT)):sha(p)for p in[campus,detail,SOURCE]}
    assert before==after
    backups=list((ROOT/'public').rglob('*.blend[0-9]*'));assert not backups,backups
    report={'status':'passed','blenderVersion':bpy.app.version_string,'sourceSha256':source_sha,
       'fileHashesBefore':before,'fileHashesAfter':after,'filesUnchangedDuringReadOnlyVerification':True,
       'campusMeshCount':len(campus_rows),'hiddenStructureMeshCount':len(detail_rows),'freshNativeImportMeshCount':len(fresh_rows),
       'campusGeometryEqualsFreshNativeGlbImport':True,'hiddenComparisonGeometryEqualsFreshNativeGlbImport':True,
       'geometryCompared':['Ordered mesh vertex arrays','Ordered loop vertex indices','Polygon loop starts/counts','World transforms','Part/entity identity multisets'],
       'comparisonPolicy':'Native Blender import equivalence for structural model, not raw accessor topology equivalence; detailed observed scans checked directly against original standard GLB buffers.',
       'detailSceneCount':2,'hiddenComparisonSourceCurrent':True,'hiddenComparisonRemainsHidden':True,
       'hiddenComparisonVerificationEvaluation':'Temporarily enabled viewport evaluation without saving, to avoid stale cached world matrices of hidden objects; restored hidden state afterwards.',
       'gardenBRemainsOriginalLocalFrame':True,'gardenHasNoCampusComparison':True,
       'observedScanChecks':scan_reports,'publicBlendBackupFiles':[],
       'savedOrModifiedByVerifier':False}
    (review/'final-delivery-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print('FINAL_BLEND_VERIFICATION',json.dumps(report,ensure_ascii=False))


if __name__=='__main__':main()
