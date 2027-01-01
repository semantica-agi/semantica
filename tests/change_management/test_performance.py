"""
Performance and Latency Tests for Enhanced Change Management Module

This module provides comprehensive performance testing for all change management
components including storage backends, version managers, and diff algorithms.
"""

import gc
import time
import tempfile
import os
import threading
import statistics
import tracemalloc
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import count
from typing import List, Dict, Any, Tuple

import pytest

# psutil is not declared in any extra and is not in base-deps.txt.
# Every test class's setup_method builds a PerformanceTestSuite, which
# calls psutil.Process() to measure RSS, so the whole module needs it.
pytest.importorskip("psutil")
import psutil  # noqa: E402

from semantica.change_management import (
    TemporalVersionManager,
    OntologyVersionManager,
    InMemoryVersionStorage,
    SQLiteVersionStorage,
    ChangeLogEntry,
    compute_checksum,
    verify_checksum
)

# The assertions here are wall-clock times and memory footprints against
# absolute thresholds, so they measure the machine as much as the code. On a
# shared CI runner one or another of them goes over on different runs -- two
# runs of the same commit failed on two different tests -- which turns
# unrelated pull requests red at random. They still run locally, where the
# numbers mean something. Gating them for real belongs in a dedicated
# performance job, not in the correctness suite.
pytestmark = pytest.mark.skipif(
    os.environ.get("CI", "").lower() in {"1", "true"},
    reason="absolute performance thresholds are not meaningful on shared CI runners",
)


class PerformanceTestSuite:
    """Comprehensive performance test suite for change management module."""
    
    def __init__(self):
        """Initialize performance test suite."""
        self.results = {}
        self.process = psutil.Process()
    
    def measure_time(
        self, func, *args, warmup: int = 1, repeats: int = 5, **kwargs
    ) -> Tuple[Any, float]:
        """Measure execution time of a function, best-of-N after a warmup.

        One untimed warmup call runs first, then ``repeats`` timed calls;
        the smallest timed duration is reported, with the result of the
        last timed call. A single sample of a sub-second operation largely
        measures the runner -- one CI run saw a durable save take 80ms
        against ~3.6ms locally while the in-memory side stayed normal --
        so every bound measured through here gets the same warmup and
        best-of treatment instead of only the two #2363 named
        individually (#2363).

        ``func`` must be safely repeatable. Read-only operations can be
        passed directly, e.g. ``measure_time(storage.get, label)``.
        Operations that reject duplicate labels (both storage backends'
        ``save``, the version managers' ``create_snapshot``) must be
        wrapped in a zero-argument callable that builds fresh state --
        a new label -- on every call, as the storage and manager tests
        below do.

        Garbage collection is paused for the measurement, as ``timeit``
        does. Late in the full suite the heap holds millions of objects,
        and a full collection that happens to start inside the call added
        ~0.8s to one snapshot and failed its 500ms bound on CI (#2167).

        Pass ``warmup=0, repeats=1`` for the old single-sample behaviour.
        """
        if warmup < 0:
            raise ValueError(f"warmup must be >= 0, got {warmup}")
        if repeats < 1:
            raise ValueError(f"repeats must be >= 1, got {repeats}")

        gc_was_enabled = gc.isenabled()
        gc.disable()
        try:
            for _ in range(warmup):
                func(*args, **kwargs)

            result = None
            best_time = None
            for _ in range(repeats):
                start_time = time.perf_counter()
                result = func(*args, **kwargs)
                duration = time.perf_counter() - start_time
                if best_time is None or duration < best_time:
                    best_time = duration
        finally:
            if gc_was_enabled:
                gc.enable()
        return result, best_time
    
    def measure_memory(self, func, *args, **kwargs) -> Tuple[Any, float]:
        """Measure memory usage of a function."""
        initial_memory = self.process.memory_info().rss / 1024 / 1024  # MB
        result = func(*args, **kwargs)
        final_memory = self.process.memory_info().rss / 1024 / 1024  # MB
        return result, final_memory - initial_memory
    
    def measure_traced_memory(self, func, *args, **kwargs) -> Tuple[Any, float]:
        """Measure the Python memory ``func`` retains, in megabytes.

        ``measure_memory`` diffs whole-process RSS, which also counts what
        earlier tests left on the heap and what the allocator kept, so its
        delta moved with test order (#2363). ``tracemalloc`` scopes the
        measurement to allocations made during this call instead. Tracing
        is started and stopped here unless it was already running, in
        which case the delta around the call is reported.
        """
        was_tracing = tracemalloc.is_tracing()
        if not was_tracing:
            tracemalloc.start()
        try:
            before = tracemalloc.get_traced_memory()[0]
            result = func(*args, **kwargs)
            after = tracemalloc.get_traced_memory()[0]
        finally:
            if not was_tracing:
                tracemalloc.stop()
        return result, (after - before) / 1024 / 1024
    
    def generate_test_graph(self, num_entities: int, num_relationships: int) -> Dict[str, Any]:
        """Generate test knowledge graph with specified size."""
        entities = []
        for i in range(num_entities):
            entities.append({
                "id": f"entity_{i}",
                "name": f"Entity {i}",
                "type": f"Type_{i % 10}",
                "description": f"Description for entity {i}" * 5,  # Make it longer
                "properties": {
                    "category": f"Category_{i % 5}",
                    "score": i * 0.1,
                    "active": i % 2 == 0
                }
            })
        
        relationships = []
        for i in range(num_relationships):
            source_idx = i % num_entities
            target_idx = (i + 1) % num_entities
            relationships.append({
                "source": f"entity_{source_idx}",
                "target": f"entity_{target_idx}",
                "type": f"relation_type_{i % 5}",
                "weight": i * 0.01,
                "properties": {
                    "strength": i % 10,
                    "confidence": 0.8 + (i % 20) * 0.01
                }
            })
        
        return {
            "entities": entities,
            "relationships": relationships
        }
    
    def generate_test_ontology(self, num_classes: int, num_properties: int) -> Dict[str, Any]:
        """Generate test ontology with specified size."""
        classes = [f"Class_{i}" for i in range(num_classes)]
        properties = [f"property_{i}" for i in range(num_properties)]
        individuals = [f"individual_{i}" for i in range(num_classes // 2)]
        axioms = [f"Class_{i} hasProperty property_{i % num_properties}" for i in range(num_classes)]
        
        return {
            "uri": "https://test.com/ontology",
            "version_info": {"version": "1.0", "date": "2024-01-30"},
            "structure": {
                "classes": classes,
                "properties": properties,
                "individuals": individuals,
                "axioms": axioms
            }
        }


class TestMeasureTime:
    """measure_time: GC pause (#2167) and warmup + best-of-N (#2363)."""

    def test_gc_is_paused_during_the_call_and_restored_after(self):
        suite = PerformanceTestSuite()
        enabled, _ = suite.measure_time(gc.isenabled)
        assert enabled is False
        assert gc.isenabled()

    def test_gc_is_restored_when_the_call_raises(self):
        def boom():
            raise RuntimeError("boom")

        with pytest.raises(RuntimeError):
            PerformanceTestSuite().measure_time(boom)
        assert gc.isenabled()

    def test_gc_stays_disabled_if_it_was_disabled_before(self):
        gc.disable()
        try:
            PerformanceTestSuite().measure_time(lambda: None)
            assert not gc.isenabled()
        finally:
            gc.enable()

    def test_warmup_is_untimed_and_the_best_timed_call_is_reported(self):
        calls = []
        delays = iter([0.20, 0.10, 0.02, 0.05])

        def slow():
            delay = next(delays)
            calls.append(delay)
            time.sleep(delay)
            return len(calls)

        result, elapsed = PerformanceTestSuite().measure_time(
            slow, warmup=1, repeats=3
        )

        # The 0.20s warmup and the 0.10s first timed call are not reported;
        # the result is the last timed call's.
        assert len(calls) == 4
        assert result == 4
        assert 0.015 <= elapsed < 0.06
        assert gc.isenabled()

    def test_single_sample_mode_calls_once(self):
        calls = []
        result, _ = PerformanceTestSuite().measure_time(
            lambda: calls.append(1), warmup=0, repeats=1
        )

        assert result is None
        assert len(calls) == 1

    def test_invalid_warmup_and_repeats_are_rejected(self):
        suite = PerformanceTestSuite()
        with pytest.raises(ValueError):
            suite.measure_time(lambda: None, warmup=-1)
        with pytest.raises(ValueError):
            suite.measure_time(lambda: None, repeats=0)


class TestStoragePerformance:
    """Test performance of storage backends."""
    
    def setup_method(self):
        """Set up test fixtures."""
        self.perf_suite = PerformanceTestSuite()
        self.test_sizes = [10, 50, 100, 500, 1000]
    
    def test_inmemory_storage_performance(self):
        """Test InMemoryVersionStorage performance across different data sizes."""
        print("\n=== InMemoryVersionStorage Performance ===")
        
        storage = InMemoryVersionStorage()
        results = {}
        
        for size in self.test_sizes:
            graph = self.perf_suite.generate_test_graph(size, size * 2)
            snapshot = {
                "label": f"test_v{size}",
                "timestamp": "2024-01-30T12:00:00Z",
                "author": "test@example.com",
                "description": f"Test snapshot with {size} entities",
                "entities": graph["entities"],
                "relationships": graph["relationships"],
                "checksum": compute_checksum(graph)
            }
            
            # Both backends reject duplicate labels, so each repetition
            # (warmup included) saves a fresh-labelled variant of the
            # snapshot. The warmup repetition saves label ``_0``, which
            # the timed gets below then read.
            save_counter = count()
            _, save_time = self.perf_suite.measure_time(
                lambda: storage.save(
                    {**snapshot, "label": f"test_v{size}_{next(save_counter)}"}
                )
            )
            
            # Test get performance
            _, get_time = self.perf_suite.measure_time(
                storage.get, f"test_v{size}_0"
            )
            
            # Test list performance
            _, list_time = self.perf_suite.measure_time(storage.list_all)
            
            results[size] = {
                "save_time": save_time,
                "get_time": get_time,
                "list_time": list_time
            }
            
            print(f"Size {size:4d}: Save={save_time*1000:6.2f}ms, Get={get_time*1000:6.2f}ms, List={list_time*1000:6.2f}ms")
        
        # Verify performance requirements
        assert results[1000]["save_time"] < 0.1, "Large snapshot save should be under 100ms"
        assert results[1000]["get_time"] < 0.05, "Large snapshot retrieval should be under 50ms"
        
        self.perf_suite.results["inmemory_storage"] = results
    
    def test_sqlite_storage_performance(self):
        """Test SQLiteVersionStorage performance across different data sizes."""
        print("\n=== SQLiteVersionStorage Performance ===")
        
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            db_path = tmp.name
        
        try:
            storage = SQLiteVersionStorage(db_path)
            results = {}
            
            for size in self.test_sizes:
                graph = self.perf_suite.generate_test_graph(size, size * 2)
                snapshot = {
                    "label": f"test_v{size}",
                    "timestamp": "2024-01-30T12:00:00Z",
                    "author": "test@example.com",
                    "description": f"Test snapshot with {size} entities",
                    "entities": graph["entities"],
                    "relationships": graph["relationships"],
                    "checksum": compute_checksum(graph)
                }
                
                # Both backends reject duplicate labels, so each repetition
                # (warmup included) saves a fresh-labelled variant of the
                # snapshot. The warmup repetition saves label ``_0``, which
                # the timed gets below then read.
                save_counter = count()
                _, save_time = self.perf_suite.measure_time(
                    lambda: storage.save(
                        {**snapshot, "label": f"test_v{size}_{next(save_counter)}"}
                    )
                )
                
                # Test get performance
                _, get_time = self.perf_suite.measure_time(
                    storage.get, f"test_v{size}_0"
                )
                
                # Test list performance
                _, list_time = self.perf_suite.measure_time(storage.list_all)
                
                results[size] = {
                    "save_time": save_time,
                    "get_time": get_time,
                    "list_time": list_time
                }
                
                print(f"Size {size:4d}: Save={save_time*1000:6.2f}ms, Get={get_time*1000:6.2f}ms, List={list_time*1000:6.2f}ms")
            
            # Verify performance requirements
            assert results[1000]["save_time"] < 0.5, "Large snapshot save should be under 500ms"
            assert results[1000]["get_time"] < 0.1, "Large snapshot retrieval should be under 100ms"
            
            self.perf_suite.results["sqlite_storage"] = results
            
        finally:
            if os.path.exists(db_path):
                os.remove(db_path)
    
    def test_storage_comparison(self):
        """Compare performance between InMemory and SQLite storage."""
        print("\n=== Storage Backend Comparison ===")
        
        # Test with medium-sized dataset
        test_size = 500
        graph = self.perf_suite.generate_test_graph(test_size, test_size * 2)
        snapshot = {
            "label": f"comparison_test",
            "timestamp": "2024-01-30T12:00:00Z",
            "author": "test@example.com",
            "description": f"Comparison test with {test_size} entities",
            "entities": graph["entities"],
            "relationships": graph["relationships"],
            "checksum": compute_checksum(graph)
        }
        
        # measure_time runs a warmup call and reports the best of several
        # timed samples, so a single-sample spike -- disk latency moved
        # SQLite save from 3.6ms locally to 80.4ms on one CI run while the
        # in-memory side stayed normal -- no longer decides the result
        # (#2363). Both backends reject duplicate labels, so each
        # repetition saves a fresh-labelled variant; the warmup repetition
        # saves ``comparison_test_0``, which the timed gets then read.
        # Assert an absolute budget instead of a ratio against the
        # in-memory time; the comparison itself stays as printed output.
        # InMemory performance
        inmemory_storage = InMemoryVersionStorage()
        inmemory_counter = count()
        _, inmemory_save = self.perf_suite.measure_time(
            lambda: inmemory_storage.save(
                {**snapshot, "label": f"comparison_test_{next(inmemory_counter)}"}
            )
        )
        _, inmemory_get = self.perf_suite.measure_time(
            inmemory_storage.get, "comparison_test_0"
        )

        # SQLite performance
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            db_path = tmp.name

        try:
            sqlite_storage = SQLiteVersionStorage(db_path)
            sqlite_counter = count()
            _, sqlite_save = self.perf_suite.measure_time(
                lambda: sqlite_storage.save(
                    {**snapshot, "label": f"comparison_test_{next(sqlite_counter)}"}
                )
            )
            _, sqlite_get = self.perf_suite.measure_time(
                sqlite_storage.get, "comparison_test_0"
            )
            
            print(f"InMemory: Save={inmemory_save*1000:6.2f}ms, Get={inmemory_get*1000:6.2f}ms")
            print(f"SQLite:   Save={sqlite_save*1000:6.2f}ms, Get={sqlite_get*1000:6.2f}ms")
            print(f"SQLite overhead: Save={sqlite_save/inmemory_save:.1f}x, Get={sqlite_get/inmemory_get:.1f}x")
            
            # The thing anyone actually cares about is that saving and
            # reading a 500-entity snapshot is not pathologically slow on
            # durable storage. A ratio against the in-memory time would
            # measure the runner's CPU-to-disk latency instead (#2363).
            assert sqlite_save < 2.0, "SQLite save of 500 entities should be under 2s"
            assert sqlite_get < 2.0, "SQLite get of 500 entities should be under 2s"
            
        finally:
            if os.path.exists(db_path):
                os.remove(db_path)


class TestVersionManagerPerformance:
    """Test performance of enhanced version managers."""
    
    def setup_method(self):
        """Set up test fixtures."""
        self.perf_suite = PerformanceTestSuite()
        self.test_sizes = [50, 100, 500, 1000, 2000]
    
    def test_temporal_version_manager_performance(self):
        """Test TemporalVersionManager performance."""
        print("\n=== TemporalVersionManager Performance ===")
        
        manager = TemporalVersionManager()
        results = {}
        
        for size in self.test_sizes:
            graph = self.perf_suite.generate_test_graph(size, size * 2)
            
            # Snapshot creation goes through storage.save, which rejects
            # duplicate labels, so each repetition (warmup included)
            # creates a fresh-labelled snapshot. The warmup repetition
            # creates label ``_0``, which the timed gets below then read.
            create_counter = count()
            _, create_time = self.perf_suite.measure_time(
                lambda: manager.create_snapshot(
                    graph,
                    f"perf_test_v{size}_{next(create_counter)}",
                    "test@example.com",
                    f"Performance test with {size} entities",
                )
            )
            
            # Test version listing performance
            _, list_time = self.perf_suite.measure_time(manager.list_versions)
            
            # Test version retrieval performance
            _, get_time = self.perf_suite.measure_time(
                manager.get_version, f"perf_test_v{size}_0"
            )
            
            results[size] = {
                "create_time": create_time,
                "list_time": list_time,
                "get_time": get_time
            }
            
            print(f"Size {size:4d}: Create={create_time*1000:6.2f}ms, List={list_time*1000:6.2f}ms, Get={get_time*1000:6.2f}ms")
        
        # Verify performance requirements (as specified in original requirements)
        assert results[2000]["create_time"] < 0.5, "Large snapshot creation should be under 500ms"
        
        self.perf_suite.results["temporal_manager"] = results
    
    def test_version_comparison_performance(self):
        """Test version comparison performance with different graph sizes."""
        print("\n=== Version Comparison Performance ===")
        
        manager = TemporalVersionManager()
        results = {}
        
        for size in [100, 500, 1000]:
            # Create two similar graphs with some differences
            graph1 = self.perf_suite.generate_test_graph(size, size * 2)
            graph2 = self.perf_suite.generate_test_graph(size + 10, size * 2 + 20)  # Slightly different
            
            # Create snapshots
            manager.create_snapshot(graph1, f"v1_{size}", "test@example.com", "Version 1")
            manager.create_snapshot(graph2, f"v2_{size}", "test@example.com", "Version 2")
            
            # Test comparison performance
            _, compare_time = self.perf_suite.measure_time(
                manager.compare_versions, f"v1_{size}", f"v2_{size}"
            )
            
            results[size] = {"compare_time": compare_time}
            print(f"Size {size:4d}: Compare={compare_time*1000:6.2f}ms")
        
        # Verify comparison performance
        assert results[1000]["compare_time"] < 1.0, "Large graph comparison should be under 1 second"
        
        self.perf_suite.results["version_comparison"] = results
    
    def test_ontology_version_manager_performance(self):
        """Test OntologyVersionManager performance with ontologies."""
        print("\n=== OntologyVersionManager Performance ===")
        
        manager = OntologyVersionManager()
        results = {}
        
        ontology_sizes = [50, 100, 500, 1000]
        
        for size in ontology_sizes:
            ontology = self.perf_suite.generate_test_ontology(size, size // 2)
            
            # Each repetition (warmup included) creates a fresh-labelled
            # snapshot, so the timed calls measure creation rather than
            # overwriting the warmup's entry.
            create_counter = count()
            _, create_time = self.perf_suite.measure_time(
                lambda: manager.create_snapshot(
                    ontology,
                    f"ont_v{size}_{next(create_counter)}",
                    "test@example.com",
                    f"Ontology with {size} classes",
                )
            )
            
            results[size] = {"create_time": create_time}
            print(f"Classes {size:4d}: Create={create_time*1000:6.2f}ms")
        
        # Test structural comparison
        ont1 = self.perf_suite.generate_test_ontology(500, 250)
        ont2 = self.perf_suite.generate_test_ontology(520, 260)  # Slightly different
        
        manager.create_snapshot(ont1, "ont_comp_1", "test@example.com", "Ontology 1")
        manager.create_snapshot(ont2, "ont_comp_2", "test@example.com", "Ontology 2")
        
        _, compare_time = self.perf_suite.measure_time(
            manager.compare_versions, "ont_comp_1", "ont_comp_2"
        )
        
        print(f"Ontology comparison: {compare_time*1000:6.2f}ms")
        
        self.perf_suite.results["ontology_manager"] = results


class TestChecksumPerformance:
    """Test checksum computation and verification performance."""
    
    def setup_method(self):
        """Set up test fixtures."""
        self.perf_suite = PerformanceTestSuite()
    
    def test_checksum_performance(self):
        """Test checksum computation performance across different data sizes."""
        print("\n=== Checksum Performance ===")
        
        results = {}
        
        for size in [100, 500, 1000, 5000, 10000]:
            graph = self.perf_suite.generate_test_graph(size, size * 2)
            
            # Test checksum computation
            _, compute_time = self.perf_suite.measure_time(compute_checksum, graph)
            
            # Test checksum verification
            checksum = compute_checksum(graph)
            graph_with_checksum = graph.copy()
            graph_with_checksum["checksum"] = checksum
            
            _, verify_time = self.perf_suite.measure_time(verify_checksum, graph_with_checksum)
            
            results[size] = {
                "compute_time": compute_time,
                "verify_time": verify_time
            }
            
            print(f"Size {size:5d}: Compute={compute_time*1000:6.2f}ms, Verify={verify_time*1000:6.2f}ms")
        
        # Verify checksum performance requirements
        assert results[10000]["compute_time"] < 0.5, "Large checksum computation should be under 500ms"
        assert results[10000]["verify_time"] < 0.5, "Large checksum verification should be under 500ms"
        
        self.perf_suite.results["checksum"] = results


class TestConcurrencyPerformance:
    """Test concurrent operations and thread safety."""
    
    def setup_method(self):
        """Set up test fixtures."""
        self.perf_suite = PerformanceTestSuite()
    
    def test_concurrent_storage_operations(self):
        """Test concurrent storage operations."""
        print("\n=== Concurrent Storage Operations ===")
        
        storage = InMemoryVersionStorage()
        num_threads = 10
        operations_per_thread = 50
        
        def worker_function(thread_id: int, label_prefix: str):
            """Worker function for concurrent testing."""
            times = []
            for i in range(operations_per_thread):
                graph = self.perf_suite.generate_test_graph(50, 100)
                snapshot = {
                    "label": f"{label_prefix}_{thread_id}_snapshot_{i}",
                    "timestamp": "2024-01-30T12:00:00Z",
                    "author": f"thread_{thread_id}@example.com",
                    "description": f"Concurrent test snapshot {i}",
                    "entities": graph["entities"],
                    "relationships": graph["relationships"],
                    "checksum": compute_checksum(graph)
                }
                
                start_time = time.perf_counter()
                storage.save(snapshot)
                end_time = time.perf_counter()
                times.append(end_time - start_time)
            
            return times
        
        def run_batch(label_prefix: str):
            """Run one concurrent batch; return (per-operation times, wall time)."""
            start_time = time.perf_counter()

            with ThreadPoolExecutor(max_workers=num_threads) as executor:
                futures = [
                    executor.submit(worker_function, i, label_prefix)
                    for i in range(num_threads)
                ]
                all_times = []

                for future in as_completed(futures):
                    thread_times = future.result()
                    all_times.extend(thread_times)

            return all_times, time.perf_counter() - start_time

        # The bounds below are properties of a whole batch, not of a
        # single operation, so they cannot go through measure_time. They
        # get the same treatment at batch level instead: a discarded
        # warmup batch (cold thread pool, allocator and caches), then the
        # fastest wall time of several timed batches with gc paused, as
        # measure_time does. The average is taken from that same fastest
        # batch, so it and the operations/second below describe one run.
        run_batch("warmup_thread")

        gc_was_enabled = gc.isenabled()
        gc.disable()
        try:
            batches = [run_batch(f"thread_batch{batch}") for batch in range(3)]
        finally:
            if gc_was_enabled:
                gc.enable()

        all_times, total_time = min(batches, key=lambda batch: batch[1])
        
        # Calculate statistics
        avg_operation_time = statistics.mean(all_times)
        max_operation_time = max(all_times)
        total_operations = num_threads * operations_per_thread
        
        print(f"Total operations: {total_operations}")
        print(f"Total time: {total_time:.2f}s")
        print(f"Operations per second: {total_operations/total_time:.1f}")
        print(f"Average operation time: {avg_operation_time*1000:.2f}ms")
        print(f"Max operation time: {max_operation_time*1000:.2f}ms")
        
        # Verify concurrent performance
        assert avg_operation_time < 0.1, "Average concurrent operation should be under 100ms"
        assert total_operations/total_time > 50, "Should handle at least 50 operations per second"
    
    def test_concurrent_version_manager_operations(self):
        """Test concurrent version manager operations."""
        print("\n=== Concurrent Version Manager Operations ===")
        
        manager = TemporalVersionManager()
        num_threads = 5
        snapshots_per_thread = 20
        
        def create_snapshots(thread_id: int):
            """Create snapshots concurrently."""
            times = []
            for i in range(snapshots_per_thread):
                graph = self.perf_suite.generate_test_graph(100, 200)
                
                start_time = time.perf_counter()
                manager.create_snapshot(
                    graph,
                    f"concurrent_t{thread_id}_s{i}",
                    f"thread{thread_id}@example.com",
                    f"Concurrent snapshot {i}"
                )
                end_time = time.perf_counter()
                times.append(end_time - start_time)
            
            return times
        
        # Run concurrent snapshot creation
        start_time = time.perf_counter()
        
        with ThreadPoolExecutor(max_workers=num_threads) as executor:
            futures = [executor.submit(create_snapshots, i) for i in range(num_threads)]
            all_times = []
            
            for future in as_completed(futures):
                thread_times = future.result()
                all_times.extend(thread_times)
        
        end_time = time.perf_counter()
        total_time = end_time - start_time
        
        # Verify all snapshots were created
        versions = manager.list_versions()
        expected_count = num_threads * snapshots_per_thread
        
        print(f"Created {len(versions)} snapshots in {total_time:.2f}s")
        print(f"Average creation time: {statistics.mean(all_times)*1000:.2f}ms")
        
        assert len(versions) == expected_count, f"Expected {expected_count} snapshots, got {len(versions)}"


class TestMemoryUsage:
    """Test memory usage and resource consumption."""
    
    def setup_method(self):
        """Set up test fixtures."""
        self.perf_suite = PerformanceTestSuite()
    
    def test_memory_usage_scaling(self):
        """Test memory usage scaling with data size."""
        print("\n=== Memory Usage Scaling ===")
        
        manager = TemporalVersionManager()
        
        memory_usage = {}
        
        for size in [100, 500, 1000, 2000]:
            graph = self.perf_suite.generate_test_graph(size, size * 2)
            
            # Create snapshot and measure the memory it retains. The RSS
            # delta this replaces counted the whole pytest process, so
            # anything an earlier test left on the heap moved the result
            # and it passed or failed with test order (#2363). Tracing is
            # scoped to the call itself.
            _, memory_used = self.perf_suite.measure_traced_memory(
                manager.create_snapshot,
                graph,
                f"memory_test_{size}",
                "test@example.com",
                f"Memory test with {size} entities"
            )
            memory_usage[size] = memory_used
            
            print(f"Size {size:4d}: Memory used: {memory_used:.1f}MB")
        
        # Verify memory usage is reasonable
        memory_per_entity = memory_usage[2000] / 2000
        print(f"Memory per entity: {memory_per_entity*1024:.2f}KB")
        
        # The 1000-entity snapshot call should retain well under 50MB of
        # Python allocations
        assert memory_usage[1000] < 50, "Memory usage should be reasonable for large datasets"


def run_comprehensive_performance_tests():
    """Run all performance tests and generate summary report."""
    print("=" * 80)
    print("COMPREHENSIVE CHANGE MANAGEMENT PERFORMANCE TEST SUITE")
    print("=" * 80)
    
    # Initialize test classes
    storage_tests = TestStoragePerformance()
    storage_tests.setup_method()
    
    manager_tests = TestVersionManagerPerformance()
    manager_tests.setup_method()
    
    checksum_tests = TestChecksumPerformance()
    checksum_tests.setup_method()
    
    concurrency_tests = TestConcurrencyPerformance()
    concurrency_tests.setup_method()
    
    memory_tests = TestMemoryUsage()
    memory_tests.setup_method()
    
    # Run all tests
    try:
        # Storage performance tests
        storage_tests.test_inmemory_storage_performance()
        storage_tests.test_sqlite_storage_performance()
        storage_tests.test_storage_comparison()
        
        # Version manager performance tests
        manager_tests.test_temporal_version_manager_performance()
        manager_tests.test_version_comparison_performance()
        manager_tests.test_ontology_version_manager_performance()
        
        # Checksum performance tests
        checksum_tests.test_checksum_performance()
        
        # Concurrency tests
        concurrency_tests.test_concurrent_storage_operations()
        concurrency_tests.test_concurrent_version_manager_operations()
        
        # Memory usage tests
        memory_tests.test_memory_usage_scaling()
        
        print("\n" + "=" * 80)
        print("ALL PERFORMANCE TESTS COMPLETED SUCCESSFULLY!")
        print("=" * 80)
        
        return True
        
    except Exception as e:
        print(f"\nPERFORMANCE TEST FAILED: {e}")
        return False


if __name__ == "__main__":
    success = run_comprehensive_performance_tests()
    exit(0 if success else 1)
