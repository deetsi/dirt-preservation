import importlib.util,json,struct,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('extract',ROOT/'tools/catalog/Extract_DR1Catalog.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class ExtractionTests(unittest.TestCase):
 def test_synthetic_database_and_patch(self):
  schema=b'<schema><schemaVersion version="123"/><table name="cars"><field name="id" type="int"/><field name="name" type="string"/></table></schema>'
  data=b'SBDN'+struct.pack('<IHHIHHiiI',123,0,0x2a2b,1,0x2a2d,0,490,0,4)+bytes(4)+b'car\0'
  expected={'cars':[{'id':490,'name':'car'}]}
  self.assertEqual(m.parse_database(data,schema),expected)
  self.assertEqual(m.parse_database(b'PBDN'+bytes(4)+data[4:],schema),expected)
  with self.assertRaises(ValueError):m.parse_database(data.replace(b'SBDN',b'junk'),schema)
  with self.assertRaises(ValueError):m.cstring(b'a\0',99)
 def test_synthetic_language(self):
  data=b'LNGF'+bytes(4)
  data+=b'SIDA'+struct.pack('>II',8,1)+bytes(8)
  data+=b'SIDB'+struct.pack('>I',5)+b'name\0'
  data+=b'LNGB'+struct.pack('>I',4)+b'car\0'
  self.assertEqual(m.parse_language(data),{'name':'car'})
 def test_reject_unknown_executable(self):
  with self.assertRaises(ValueError):m.archive_plan(bytes(200),100)
if __name__=='__main__':unittest.main()
