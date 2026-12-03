resource r0 {
    protocol C;

    net {
        # zachowawcza polityka split-brain — DRBD nie rozstrzyga sam
        after-sb-0pri discard-zero-changes;
        after-sb-1pri disconnect;
        after-sb-2pri disconnect;
    }

    disk {
        on-io-error detach;
        fencing resource-and-stonith;   # I/O wstrzymane do potwierdzenia ogrodzenia (handler z łatką ~0,07 s)
    }

    handlers {
        # Pacemaker 3 wymaga roli Promoted (rola Master jest odrzucana przez schemat CIB)
        fence-peer "/usr/lib/drbd/crm-fence-peer.sh --role=Promoted";
        after-resync-target "/usr/lib/drbd/crm-unfence-peer.sh";
    }

    on node1 {
        device    /dev/drbd0;
        disk      /dev/vg_cluster/lv_drbd;
        address   10.10.10.1:7788;
        meta-disk internal;
    }

    on node2 {
        device    /dev/drbd0;
        disk      /dev/vg_cluster/lv_drbd;
        address   10.10.10.2:7788;
        meta-disk internal;
    }
}
