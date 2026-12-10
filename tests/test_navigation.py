"""Use a temporary database; never start ROS or send vehicle commands."""
import sys,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'web_viewer'))
import navigation
from fastapi import FastAPI
from fastapi.testclient import TestClient

class NavigationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();root=Path(self.tmp.name)
        self.patch=patch.multiple(navigation,ROOT=root,DB=root/'data/navigation.sqlite3');self.patch.start()
        folder=root/'maps/example';folder.mkdir(parents=True)
        self.cloud=folder/'pointcloud_map.pcd';self.cloud.write_bytes(b'example')
        self.hdmap=folder/'lanelet2_map.osm';self.hdmap.write_text('<osm><node id="1"><tag k="local_x" v="1"/><tag k="local_y" v="2"/><tag k="ele" v="460"/></node><node id="2"><tag k="local_x" v="3"/><tag k="local_y" v="4"/><tag k="ele" v="460"/></node><way id="3"><nd ref="1"/><nd ref="2"/></way><relation id="4"><member type="way" ref="3" role="left"/></relation></osm>')
        app=FastAPI();app.include_router(navigation.router);self.client=TestClient(app)
        self.headers={'origin':'http://testserver'}
    def tearDown(self):self.patch.stop();self.tmp.cleanup()
    def payload(self):return {'name':'测试地图','pointcloud_path':str(self.cloud),'hdmap_path':str(self.hdmap),'stations':[{'id':'s1','name':'入口','x':1,'y':2,'z':460,'yaw':1.57},{'id':'s2','name':'出口','x':3,'y':4,'z':460,'yaw':0}]}
    def test_map_and_ordered_task_persist(self):
        r=self.client.post('/api/navigation/maps',json=self.payload(),headers=self.headers);self.assertEqual(r.status_code,200)
        m=r.json();self.assertEqual(len(m['stations']),2)
        r=self.client.post('/api/navigation/tasks',json={'map_id':m['id'],'name':'往返','station_ids':['s2','s1','s2']},headers=self.headers)
        self.assertEqual(r.status_code,200)
        self.assertEqual(self.client.get('/api/navigation/tasks').json()[0]['station_ids'],['s2','s1','s2'])
        self.assertEqual(len(self.client.get('/api/navigation/maps/'+m['id']+'/lanes').json()),1)
    def test_origin_required_and_path_restricted(self):
        self.assertEqual(self.client.post('/api/navigation/maps',json=self.payload()).status_code,403)
        p=self.payload();p['hdmap_path']=str(Path(self.tmp.name)/'outside.osm')
        self.assertEqual(self.client.post('/api/navigation/maps',json=p,headers=self.headers).status_code,400)
    def test_deleted_station_rejected_without_starting(self):
        m=self.client.post('/api/navigation/maps',json=self.payload(),headers=self.headers).json()
        r=self.client.post('/api/navigation/tasks',json={'map_id':m['id'],'station_ids':['missing']},headers=self.headers)
        self.assertEqual(r.status_code,400)
    def test_unmatched_runtime_map_cannot_drive(self):
        m=self.client.post('/api/navigation/maps',json=self.payload(),headers=self.headers).json()
        task=self.client.post('/api/navigation/tasks',json={'map_id':m['id'],'station_ids':['s1']},headers=self.headers).json()
        with patch.object(navigation.subprocess,'Popen') as launch:
            r=self.client.post('/api/navigation/tasks/'+task['id']+'/run',json={},headers=self.headers)
            self.assertEqual(r.status_code,409);launch.assert_not_called()
    def test_stale_live_snapshot_is_marked(self):
        folder=navigation.ROOT/'runs/real-navigation';folder.mkdir(parents=True)
        (folder/'live.json').write_text(json.dumps({'received_at':0,'points':[[1,2,3]]}))
        self.assertTrue(self.client.get('/api/navigation/live').json()['stale'])

    def test_folder_draft_then_save_and_edit_same_database_map(self):
        folder=self.cloud.parent
        (folder/'map_projector_info.yaml').write_text('projector_type: LocalCartesian\n')
        original=self.hdmap.read_bytes()
        draft=self.client.post('/api/navigation/import-folder',json={'folder_path':str(folder)},headers=self.headers).json()
        self.assertTrue(draft['draft'])
        self.assertEqual(self.client.get('/api/navigation/maps').json(),[])
        draft.update(name='组合地图',stations=self.payload()['stations'])
        saved=self.client.post('/api/navigation/maps',json=draft,headers=self.headers).json()
        self.assertFalse(saved['id'].startswith('draft-'))
        self.assertEqual(saved['projector_path'],str(folder/'map_projector_info.yaml'))
        saved['stations'][0]['name']='修改后的入口'
        updated=self.client.post('/api/navigation/maps',json=saved,headers=self.headers).json()
        self.assertEqual(updated['id'],saved['id'])
        self.assertEqual(len(self.client.get('/api/navigation/maps').json()),1)
        self.assertEqual(updated['stations'][0]['name'],'修改后的入口')
        self.assertEqual(self.hdmap.read_bytes(),original)

    def test_folder_requires_projector(self):
        response=self.client.post('/api/navigation/import-folder',json={'folder_path':str(self.cloud.parent)},headers=self.headers)
        self.assertEqual(response.status_code,400)
