package demo;

import java.util.Optional;

/** Product code for the judge_report.py self-test. Not compiled. */
public class OwnerController {

    private final OwnerRepository owners;

    public OwnerController(OwnerRepository owners) {
        this.owners = owners;
    }

    public String update(int ownerId, Owner owner) {
        if (owner.getTelephone() == null || !owner.getTelephone().matches("\\d{10}")) {
            return "owners/form";
        }
        owner.setId(ownerId);
        owners.save(owner);
        return "redirect:/owners/" + ownerId;
    }

    public Optional<Owner> find(int ownerId) {
        return owners.findById(ownerId);
    }
}
