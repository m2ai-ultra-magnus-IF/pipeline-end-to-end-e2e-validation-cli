"""Tests for synthetic workload generator."""
import pytest
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from src.workload import WorkloadGenerator, Workload


@pytest.fixture
def generator():
    """Create a WorkloadGenerator instance for testing."""
    return WorkloadGenerator()


def test_generate_http_workload_basic(generator):
    """Test basic HTTP workload generation."""
    workload = generator.generate_http_workload("test-pipeline")

    assert isinstance(workload, Workload)
    assert workload.workload_type == "http"
    assert workload.workload_id is not None
    assert len(workload.workload_id) == 36  # UUID length

    # Check payload structure
    assert "workload_id" in workload.payload
    assert workload.payload["workload_id"] == workload.workload_id
    assert workload.payload["pipeline_name"] == "test-pipeline"
    assert workload.payload["type"] == "synthetic_validation"
    assert "timestamp" in workload.payload
    assert "data" in workload.payload

    # Check metadata
    assert workload.metadata["pipeline_name"] == "test-pipeline"


def test_generate_http_workload_with_extra_data(generator):
    """Test HTTP workload generation with extra data."""
    extra_data = {
        "custom_field": "custom_value",
        "user_id": 12345
    }
    workload = generator.generate_http_workload("test-pipeline", extra_data=extra_data)

    # Verify extra data is merged into payload data section
    assert workload.payload["data"]["custom_field"] == "custom_value"
    assert workload.payload["data"]["user_id"] == 12345

    # Verify base data is still present
    assert "test_value" in workload.payload["data"]
    assert "created_at" in workload.payload["data"]


def test_generate_file_workload_json(generator, tmp_path):
    """Test JSON file workload generation."""
    workload = generator.generate_file_workload(
        pipeline_name="test-pipeline",
        target_dir=str(tmp_path),
        filename_prefix="test"
    )

    assert isinstance(workload, Workload)
    assert workload.workload_type == "file"
    assert workload.workload_id is not None

    # Check metadata
    assert "filepath" in workload.metadata
    assert "filename" in workload.metadata
    assert workload.metadata["pipeline_name"] == "test-pipeline"
    assert workload.metadata["file_format"] == "json"

    # Verify file exists
    filepath = Path(workload.metadata["filepath"])
    assert filepath.exists()
    assert filepath.suffix == ".json"
    assert filepath.name.startswith("test_")

    # Verify file content is valid JSON
    content = json.loads(filepath.read_text())
    assert content["workload_id"] == workload.workload_id
    assert content["pipeline_name"] == "test-pipeline"
    assert content["type"] == "synthetic_file_validation"
    assert "timestamp" in content


def test_generate_file_workload_xml(generator, tmp_path):
    """Test XML file workload generation."""
    workload = generator.generate_file_workload(
        pipeline_name="test-pipeline",
        target_dir=str(tmp_path),
        filename_prefix="test",
        file_format="xml"
    )

    assert isinstance(workload, Workload)
    assert workload.workload_type == "file"
    assert workload.metadata["file_format"] == "xml"

    # Verify file exists
    filepath = Path(workload.metadata["filepath"])
    assert filepath.exists()
    assert filepath.suffix == ".xml"

    # Verify file content is valid XML
    xml_content = filepath.read_text()
    root = ET.fromstring(xml_content)

    # Check XML structure
    assert root.tag == "workload"
    workload_id_elem = root.find("workload_id")
    assert workload_id_elem is not None
    assert workload_id_elem.text == workload.workload_id

    pipeline_name_elem = root.find("pipeline_name")
    assert pipeline_name_elem is not None
    assert pipeline_name_elem.text == "test-pipeline"

    type_elem = root.find("type")
    assert type_elem is not None
    assert type_elem.text == "synthetic_file_validation"


def test_generate_file_workload_invalid_format(generator, tmp_path):
    """Test that invalid file format raises ValueError."""
    with pytest.raises(ValueError, match="Unsupported file format"):
        generator.generate_file_workload(
            pipeline_name="test-pipeline",
            target_dir=str(tmp_path),
            file_format="yaml"
        )


def test_generate_file_workload_creates_directory(generator, tmp_path):
    """Test that file workload generator creates target directory if it doesn't exist."""
    target_dir = tmp_path / "subdir" / "nested"
    assert not target_dir.exists()

    workload = generator.generate_file_workload(
        pipeline_name="test-pipeline",
        target_dir=str(target_dir)
    )

    # Verify directory was created
    assert target_dir.exists()
    assert Path(workload.metadata["filepath"]).parent == target_dir


def test_generate_json_data_without_schema(generator):
    """Test JSON data generation without schema."""
    data = generator.generate_json_data()

    assert isinstance(data, dict)
    assert "id" in data
    assert "timestamp" in data
    assert "type" in data
    assert data["type"] == "test"

    # Verify id is a valid UUID
    assert len(data["id"]) == 36


def test_generate_json_data_with_schema(generator):
    """Test JSON data generation with custom schema."""
    schema = {
        "custom_field": "value",
        "number": 42,
        "nested": {"key": "value"}
    }
    data = generator.generate_json_data(schema=schema)

    # Verify base fields are present
    assert "id" in data
    assert "timestamp" in data
    assert "type" in data

    # Verify schema fields are merged
    assert data["custom_field"] == "value"
    assert data["number"] == 42
    assert data["nested"] == {"key": "value"}


def test_generate_json_data_schema_overrides_base(generator):
    """Test that schema can override base fields."""
    schema = {"type": "custom_type"}
    data = generator.generate_json_data(schema=schema)

    # Verify schema overrides base type
    assert data["type"] == "custom_type"


def test_generate_xml_data_without_schema(generator):
    """Test XML data generation without schema."""
    xml_string = generator.generate_xml_data()

    assert isinstance(xml_string, str)
    assert "<?xml" in xml_string  # XML declaration

    # Parse and verify structure
    root = ET.fromstring(xml_string)
    assert root.tag == "test_data"

    id_elem = root.find("id")
    assert id_elem is not None
    assert len(id_elem.text) == 36  # UUID

    type_elem = root.find("type")
    assert type_elem is not None
    assert type_elem.text == "test"

    timestamp_elem = root.find("timestamp")
    assert timestamp_elem is not None


def test_generate_xml_data_with_schema(generator):
    """Test XML data generation with custom schema."""
    schema = {
        "custom_field": "value",
        "number": 42
    }
    xml_string = generator.generate_xml_data(schema=schema)

    root = ET.fromstring(xml_string)

    # Verify base fields
    assert root.find("id") is not None
    assert root.find("timestamp") is not None

    # Verify schema fields
    custom_field_elem = root.find("custom_field")
    assert custom_field_elem is not None
    assert custom_field_elem.text == "value"

    number_elem = root.find("number")
    assert number_elem is not None
    assert number_elem.text == "42"


def test_workload_ids_are_unique(generator):
    """Test that multiple workload generations produce unique IDs."""
    workloads = [
        generator.generate_http_workload("pipeline-1"),
        generator.generate_http_workload("pipeline-2"),
        generator.generate_http_workload("pipeline-3")
    ]

    workload_ids = [w.workload_id for w in workloads]

    # Verify all IDs are unique
    assert len(workload_ids) == len(set(workload_ids))

    # Verify all IDs are valid UUIDs (length 36)
    assert all(len(wid) == 36 for wid in workload_ids)


def test_json_data_ids_are_unique(generator):
    """Test that multiple JSON data generations produce unique IDs."""
    data_list = [
        generator.generate_json_data(),
        generator.generate_json_data(),
        generator.generate_json_data()
    ]

    ids = [d["id"] for d in data_list]

    # Verify all IDs are unique
    assert len(ids) == len(set(ids))


def test_xml_data_contains_unique_ids(generator):
    """Test that multiple XML data generations produce unique IDs."""
    xml_list = [
        generator.generate_xml_data(),
        generator.generate_xml_data(),
        generator.generate_xml_data()
    ]

    ids = []
    for xml_string in xml_list:
        root = ET.fromstring(xml_string)
        id_elem = root.find("id")
        ids.append(id_elem.text)

    # Verify all IDs are unique
    assert len(ids) == len(set(ids))


def test_workload_payload_tracking_id(generator):
    """Test that workload_id is embedded in payload for tracking."""
    workload = generator.generate_http_workload("test-pipeline")

    # Verify workload_id is in both the Workload object and payload
    assert workload.workload_id == workload.payload["workload_id"]


def test_file_workload_payload_tracking_id(generator, tmp_path):
    """Test that workload_id is embedded in file workload payload for tracking."""
    workload = generator.generate_file_workload(
        pipeline_name="test-pipeline",
        target_dir=str(tmp_path)
    )

    # Verify workload_id is in both the Workload object and payload
    assert workload.workload_id == workload.payload["workload_id"]

    # Verify it's also in the written file
    filepath = Path(workload.metadata["filepath"])
    content = json.loads(filepath.read_text())
    assert content["workload_id"] == workload.workload_id


def test_xml_data_complex_nested_structure(generator):
    """Test XML generation with complex nested structures."""
    schema = {
        "nested_dict": {
            "level1": {
                "level2": "deep_value"
            }
        },
        "list_field": ["item1", "item2", "item3"]
    }
    xml_string = generator.generate_xml_data(schema=schema)

    root = ET.fromstring(xml_string)

    # Verify nested dict
    nested = root.find("nested_dict/level1/level2")
    assert nested is not None
    assert nested.text == "deep_value"

    # Verify list handling
    list_field = root.find("list_field")
    assert list_field is not None
    items = list_field.findall("item")
    assert len(items) == 3
    assert [item.text for item in items] == ["item1", "item2", "item3"]


def test_workload_created_at_timestamp(generator):
    """Test that workloads have created_at timestamp."""
    workload = generator.generate_http_workload("test-pipeline")

    assert workload.created_at is not None
    assert "T" in workload.created_at  # ISO format check


def test_multiple_file_workloads_different_filenames(generator, tmp_path):
    """Test that multiple file workloads generate different filenames."""
    workload1 = generator.generate_file_workload("pipeline-1", str(tmp_path))
    workload2 = generator.generate_file_workload("pipeline-2", str(tmp_path))

    filename1 = workload1.metadata["filename"]
    filename2 = workload2.metadata["filename"]

    assert filename1 != filename2
    assert Path(tmp_path / filename1).exists()
    assert Path(tmp_path / filename2).exists()
