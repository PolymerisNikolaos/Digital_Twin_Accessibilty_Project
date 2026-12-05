# Digital Twin – Accessibility Project

VR digital twin τμήματος του campus (Κτήριο Κ / Καραμανλή και Κεντρικό κτήριο Πολυτεχνικής Σχολής) που δείχνει τα εμπόδια που συναντά ένας χρήστης αμαξιδίου.
Εργαλεία: **Blender → Unity 6.6 (URP) → Meta Quest 3**.

## Άνοιγμα
1. Unity Hub → Add → αυτός ο φάκελος. Έκδοση Editor: **6000.6.7f1**.
2. Κύρια σκηνή: `Assets/_Project/Scenes/TestingScene.unity`.
3. Αν λείπουν μεγάλα αρχεία (π.χ. `.fbx` εμφανίζεται ~1 KB): `git lfs install` και μετά `git lfs pull`.

## Δομή
```
Assets/
├─ _Project/                  ← ΟΛΗ η δική μας δουλειά
│  ├─ Scenes/                 ← σκηνές (Archive/ = παλιές ή ανακτημένες)
│  ├─ Scripts/
│  │  ├─ Wheelchair/          ← κίνηση αμαξιδίου
│  │  ├─ Accessibility/       ← σημεία εμποδίων, μετρήσεις
│  │  └─ UI/                  ← χάρτης, μενού
│  ├─ Models/
│  │  ├─ Campus/              ← FBX που εξάγονται από το Blender
│  │  ├─ Scans/               ← καθαρισμένα 3D scans
│  │  ├─ Wheelchair/
│  │  └─ Characters/User/     ← user.fbx + υφές
│  ├─ Materials/  Textures/  Prefabs/  Audio/
│  └─ Settings/
│     ├─ URP/                 ← render pipeline
│     └─ Input/               ← Input System actions
└─ Starter Assets/            ← πακέτο τρίτων (δεν το αλλάζουμε)
```

**Τι ΔΕΝ μπαίνει εδώ:** αρχεία `.blend`, ακατέργαστα scans, φωτογραφίες, έγγραφα. Αυτά πάνε στον κοινό φάκελο cloud. Εδώ μπαίνουν μόνο τα τελικά, ελαφριά exports.

## Κανόνες ομάδας
- **Μόνο git** (όχι Unity Version Control/Plastic ταυτόχρονα).
- **`main`** = πάντα λειτουργικό. Δουλεύουμε σε δικό μας branch (π.χ. `wheelchair`, `campus-model`) και κάνουμε Pull Request.
- **Μία σκηνή, ένας άνθρωπος τη φορά.** Δύο άτομα στην ίδια `.unity` = δύσκολο merge. Για παράλληλη δουλειά: prefabs.
- Πάντα commit και το **`.meta`** μαζί με κάθε αρχείο. Μετακινήσεις/μετονομασίες γίνονται **μέσα από το Unity**, όχι από τον Explorer.
- Μεγάλα binary (`.fbx`, `.obj`, `.glb`, `.blend`, `.ply`, `.wav`, `.mp4`) πάνε αυτόματα σε **Git LFS** (όριο δωρεάν GitHub: 1 GB).
