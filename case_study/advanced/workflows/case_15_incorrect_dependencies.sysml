private import ScalarValues::*;

package DependencyWorkflow {
    action def ProcessRequest {

        attribute isValid : Boolean;

        action receiveRequest;
        action validateRequest;
        action rejectRequest;
        action processPayment;
        action arrangeShipment;
        action notifyCustomer;

        first start then validateRequest;
        first validateRequest then receiveRequest;

        first receiveRequest then decide validityDecision;
            if isValid then parallelFork;
            else rejectRequest;

        first rejectRequest then done;

        fork parallelFork;
        first parallelFork then processPayment;
        first parallelFork then arrangeShipment;

        first processPayment then join parallelJoin;
        first arrangeShipment then parallelJoin;

        first parallelJoin then notifyCustomer;
        first notifyCustomer then done;
    }
}
